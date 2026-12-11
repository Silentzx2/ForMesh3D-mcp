"""Low-level MCP server that forwards remote tools without reimplementing them."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import stat
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from mcp.server import Server, ServerRequestContext
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

from config import BridgeConfig, is_loopback
from errors import (
    RemoteCatalogError,
    RemoteConnectionError,
    RemoteDownloadError,
    RemoteUploadError,
)
from system_prompt import build_system_prompt
from tools import RemoteToolRegistry, dump_wire_payload, known_wire_keys
from version import __version__

logger = logging.getLogger(__name__)


def _json_size(value: Any) -> int:
    return len(
        json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode(
            "utf-8"
        )
    )


def _safe_error(message: str) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=message)],
        is_error=True,
        result_type="complete",
    )


def normalize_remote_result(remote_result: Any) -> CallToolResult:
    payload = dump_wire_payload(remote_result, error_cls=ValueError, label="tool result")
    unknown_keys = set(payload) - known_wire_keys(CallToolResult)
    if unknown_keys:
        names = ", ".join(sorted(str(key) for key in unknown_keys)[:5])
        raise ValueError(f"Remote MCP result has unsupported fields: {names}")
    # 2025-era servers (including ForMesh3D FastMCP 3.4.x) omit resultType; v2 expects complete.
    payload.setdefault("resultType", "complete")
    return CallToolResult.model_validate(payload)


_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff", ".tga"}
_MESH_EXTENSIONS = {".glb", ".obj", ".fbx", ".ply", ".stl", ".gltf", ".usdz"}


def _resolve_local_file_path(
    value: Any, *, field_name: str, must_exist: bool
) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty local path or file:// URI")
    raw = value.strip()
    is_windows_drive_path = (
        os.name == "nt"
        and len(raw) >= 3
        and raw[1] == ":"
        and raw[2] in {"/", os.sep}
    )
    parsed = urlsplit(raw) if not is_windows_drive_path else None
    if parsed is not None and parsed.scheme:
        if parsed.scheme != "file" or parsed.netloc not in {"", "localhost"}:
            raise ValueError("Only local filesystem paths and file:// URIs are supported")
        if parsed.query or parsed.fragment:
            raise ValueError("file:// URIs must not include a query or fragment")
        raw = unquote(parsed.path)
        if os.name == "nt" and len(raw) >= 3 and raw[0] == "/" and raw[2] == ":":
            raw = raw[1:]
    path = Path(raw).expanduser().resolve(strict=must_exist)
    if must_exist:
        file_stat = path.stat()
        if not stat.S_ISREG(file_stat.st_mode):
            raise ValueError("file_path must identify a regular file")
        if file_stat.st_size <= 0:
            raise ValueError("The selected file is empty")
    elif not path.parent.is_dir() or (path.exists() and not path.is_file()):
        raise ValueError("destination_path must be a file in an existing directory")
    return path


def _resolve_local_upload_path(value: Any) -> Path:
    return _resolve_local_file_path(value, field_name="file_path", must_exist=True)


def _resolve_local_download_path(value: Any) -> Path:
    return _resolve_local_file_path(value, field_name="destination_path", must_exist=False)


def _upload_result(uploaded: Any) -> CallToolResult:
    if (
        not isinstance(uploaded, dict)
        or not uploaded.get("file_id")
        or not uploaded.get("asset_id")
        or not uploaded.get("workspace_id")
    ):
        raise RemoteUploadError("ForMesh3D returned an incomplete upload response")
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(uploaded, ensure_ascii=False))],
        result_type="complete",
        structured_content=uploaded,
    )


async def _upload_from_local_file(
    remote: Any,
    arguments: dict[str, Any],
    *,
    remote_path_mode: bool = False,
    endpoint: str = "",
) -> CallToolResult:
    if set(arguments) - {"file_path", "workspace_id"}:
        raise ValueError("upload accepts only file_path and optional workspace_id")
    path = _resolve_local_upload_path(arguments.get("file_path"))
    file_stat = path.stat()
    suffix = path.suffix.lower()
    if suffix in _IMAGE_EXTENSIONS:
        file_type = "image"
    elif suffix in _MESH_EXTENSIONS:
        file_type = "mesh"
    else:
        raise ValueError("Unsupported image or mesh extension")

    workspace_id = arguments.get("workspace_id")
    if workspace_id is not None and (
        not isinstance(workspace_id, str) or not workspace_id.strip()
    ):
        raise ValueError("workspace_id must be a non-empty string when supplied")

    metadata = {
        "filename": path.name,
        "file_type": file_type,
        "file_size_bytes": file_stat.st_size,
    }
    if workspace_id is not None:
        metadata["workspace_id"] = workspace_id

    if remote_path_mode:
        # Servers that read server-side paths share this filesystem only when they run
        # on this host; never leak a local path to a remote endpoint.
        if not is_loopback(urlsplit(endpoint).hostname or ""):
            raise RemoteUploadError(
                "This ForMesh3D server only accepts server-side file paths. Upload "
                "requires a server that shares this filesystem (loopback endpoint) "
                "or a backend with a streamed upload route."
            )
        remote_arguments: dict[str, Any] = {"file_path": str(path)}
        if workspace_id is not None:
            remote_arguments["workspace_id"] = workspace_id
        result = normalize_remote_result(await remote.call_tool("upload", remote_arguments))
        if result.is_error:
            return result
        return _upload_result(result.structured_content)

    ticket_result = normalize_remote_result(await remote.call_tool("upload", metadata))
    if ticket_result.is_error:
        return ticket_result
    ticket = ticket_result.structured_content
    if not isinstance(ticket, dict):
        raise RemoteUploadError("ForMesh3D returned an invalid upload ticket")
    upload_path = ticket.get("upload_path")
    upload_token = ticket.get("upload_token")
    if ticket.get("file_size_bytes") != file_stat.st_size:
        raise RemoteUploadError("ForMesh3D upload ticket size does not match the local file")
    if (
        not isinstance(upload_path, str)
        or not upload_path.startswith("/api/v1/file-upload/direct/")
        or "?" in upload_path
        or "#" in upload_path
        or ".." in upload_path
        or not isinstance(upload_token, str)
        or not upload_token
    ):
        raise RemoteUploadError("ForMesh3D returned an unsafe or incomplete upload ticket")

    uploaded = await remote.upload_file(
        upload_path=upload_path,
        upload_token=upload_token,
        local_path=path,
        expected_size=file_stat.st_size,
    )
    return _upload_result(uploaded)


_DOWNLOAD_FORMATS = {"glb", "obj", "fbx", "ply", "stl", "gltf", "usdz"}


def _download_route(download_url: Any, file_id: str) -> str:
    """Validate the backend route and return a same-origin relative path.

    The backend may return an absolute URL built from its internal origin; the
    bridge always fetches it from the configured MCP origin so only the path matters.
    """
    expected_path = f"/api/v1/file-upload/download/{file_id}"
    if not isinstance(download_url, str) or not download_url.strip():
        raise RemoteDownloadError("ForMesh3D returned an invalid download route")
    parsed = urlsplit(download_url.strip())
    if (parsed.scheme or parsed.netloc) and (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise RemoteDownloadError("ForMesh3D returned an invalid download route")
    if parsed.path != expected_path or parsed.query or parsed.fragment:
        raise RemoteDownloadError("ForMesh3D returned an invalid download route")
    return expected_path


async def _download_to_local_file(remote: Any, arguments: dict[str, Any]) -> CallToolResult:
    allowed = {"file_id", "destination_path"}
    if "format" in arguments:
        allowed.add("format")
    if set(arguments) != allowed:
        raise ValueError(
            "download_asset accepts only file_id and destination_path, plus optional format"
        )
    file_id = arguments.get("file_id")
    if not isinstance(file_id, str) or not file_id.strip():
        raise ValueError("file_id must be a non-empty string")
    destination = _resolve_local_download_path(arguments.get("destination_path"))

    format_param = arguments.get("include_format")
    if format_param is None:
        format_param = arguments.get("format")
    if format_param is not None:
        if not isinstance(format_param, str) or format_param.lower() not in _DOWNLOAD_FORMATS:
            raise ValueError(
                "format must be one of: " + ", ".join(sorted(_DOWNLOAD_FORMATS))
            )
        format_param = format_param.lower()

    # Call backend download_asset to get metadata and download URL
    remote_result = normalize_remote_result(
        await remote.call_tool("download_asset", {"file_id": file_id})
    )
    if remote_result.is_error:
        return remote_result
    metadata = remote_result.structured_content

    # Build download URL with format conversion if requested
    if format_param:
        download_path = f"/api/v1/file-upload/download/{file_id}?format={format_param}"
        # For format conversion, we don't know expected size/sha256 upfront
        size_bytes, content_type = await remote.download_file(
            download_path=download_path,
            local_path=destination,
            expected_size=None,
            expected_sha256=None,
        )
        filename = metadata.get("filename") if isinstance(metadata, dict) else None
        if not isinstance(filename, str) or not filename:
            filename = Path(destination.name).name
            if "." not in filename:
                filename = destination.name
    else:
        metadata_dict = metadata if isinstance(metadata, dict) else {}
        expected_path = _download_route(metadata_dict.get("download_url"), file_id)

        expected_size = metadata_dict.get("file_size_bytes")
        if (
            isinstance(expected_size, bool)
            or not isinstance(expected_size, int)
            or expected_size <= 0
        ):
            raise RemoteDownloadError("ForMesh3D returned invalid exact file-size metadata")
        expected_sha256 = metadata_dict.get("sha256")
        if expected_sha256 is not None and not isinstance(expected_sha256, str):
            raise RemoteDownloadError("ForMesh3D returned invalid SHA-256 metadata")
        size_bytes, content_type = await remote.download_file(
            download_path=expected_path,
            local_path=destination,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
        )
        filename = metadata_dict.get("filename")
        if not isinstance(filename, str) or not filename:
            filename = destination.name

    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=f"Saved {filename} ({size_bytes} bytes) to {destination}",
            )
        ],
        result_type="complete",
        structured_content={
            "file_id": file_id,
            "filename": filename,
            "content_type": content_type,
            "size_bytes": size_bytes,
            "saved_to": str(destination),
        },
    )


def build_proxy_server(
    remote: Any,
    registry: RemoteToolRegistry,
    config: BridgeConfig,
) -> Server[Any]:
    semaphore = asyncio.Semaphore(config.max_concurrent_calls)

    async def list_tools(
        _ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        try:
            return await registry.list_page(params.cursor if params is not None else None)
        except ValueError:
            raise
        except Exception as exc:
            logger.warning("Remote tool catalog request failed (%s)", type(exc).__name__)
            raise RemoteCatalogError(
                "Could not retrieve the current ForMesh3D remote tool catalog"
            ) from None

    async def call_tool(
        _ctx: ServerRequestContext[Any], params: CallToolRequestParams
    ) -> CallToolResult:
        try:
            tool: Tool | None = await registry.resolve(params.name)
        except RemoteConnectionError as exc:
            return _safe_error(str(exc))
        except Exception as exc:
            logger.warning("Remote tool catalog refresh failed (%s)", type(exc).__name__)
            return _safe_error(
                "Could not refresh the ForMesh3D tool catalog. Check the remote endpoint and token."
            )
        if tool is None:
            return _safe_error(f"ForMesh3D does not currently expose a tool named {params.name!r}.")

        arguments = params.arguments or {}
        if params.name in {"upload", "upload_image"}:
            try:
                argument_size = _json_size(arguments)
            except (TypeError, ValueError):
                return _safe_error("Upload arguments must contain valid JSON values.")
            if argument_size > config.max_argument_bytes:
                return _safe_error(
                    f"Upload arguments exceed the local limit of {config.max_argument_bytes} bytes."
                )
            try:
                async with semaphore:
                    return await _upload_from_local_file(
                        remote,
                        arguments,
                        remote_path_mode=registry.upload_requires_file_path(params.name),
                        endpoint=config.remote_url,
                    )
            except asyncio.CancelledError:
                raise
            except (ValueError, RemoteUploadError) as exc:
                return _safe_error(str(exc))
            except OSError:
                return _safe_error(
                    "The local file could not be read. Verify the path and file permissions."
                )
            except Exception as exc:
                logger.warning(
                    "Direct upload failed (%s); server status may be unknown",
                    type(exc).__name__,
                )
                return _safe_error(
                    "Direct upload failed or timed out; its status may be unknown. "
                    "Check the workspace before retrying. The bridge does not replay uploads."
                )
        if params.name == "download_asset":
            try:
                argument_size = _json_size(arguments)
            except (TypeError, ValueError):
                return _safe_error("Download arguments must contain valid JSON values.")
            if argument_size > config.max_argument_bytes:
                return _safe_error(
                    f"Download arguments exceed the local limit of "
                    f"{config.max_argument_bytes} bytes."
                )
            try:
                async with semaphore:
                    return await _download_to_local_file(remote, arguments)
            except asyncio.CancelledError:
                raise
            except (ValueError, RemoteDownloadError) as exc:
                return _safe_error(str(exc))
            except OSError:
                return _safe_error(
                    "The download destination could not be written. Check the path and permissions."
                )
            except Exception as exc:
                logger.warning("Direct download failed (%s)", type(exc).__name__)
                return _safe_error(
                    "Direct download failed or timed out; the incomplete file was removed. "
                    "Check the connection and retry."
                )
        try:
            argument_size = _json_size(arguments)
        except (TypeError, ValueError):
            return _safe_error("Tool arguments must contain valid JSON values.")
        if argument_size > config.max_argument_bytes:
            return _safe_error(
                f"Tool arguments exceed the local limit of {config.max_argument_bytes} bytes."
            )

        try:
            async with semaphore:
                remote_result = await remote.call_tool(params.name, arguments)
            result = normalize_remote_result(remote_result)
            result_payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
            result_size = _json_size(result_payload)
            if result_size > config.max_result_bytes:
                return _safe_error(
                    "The remote tool result exceeded the local forwarding limit. "
                    "The ForMesh3D operation may already have completed; check its job/workspace "
                    "status before retrying."
                )
            return result
        except asyncio.CancelledError:
            raise
        except RemoteConnectionError as exc:
            # Raised only before the request is dispatched (during session establishment).
            return _safe_error(str(exc))
        except Exception as exc:
            # Do not include exception text: HTTP/MCP errors can expose URLs or server details.
            logger.warning("Remote tool call failed (%s)", type(exc).__name__)
            return _safe_error(
                "The ForMesh3D remote call failed or timed out. Its execution status may be "
                "unknown; check the ForMesh3D job/workspace before retrying. "
                "This bridge does not replay tool calls."
            )

    return Server(
        "ForMesh3D MCP Bridge",
        version=__version__,
        instructions=build_system_prompt(registry.tool_names),
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
