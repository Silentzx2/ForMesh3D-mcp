"""One reusable authenticated Streamable HTTP MCP client."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
from contextlib import AsyncExitStack, suppress
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult

from config import BridgeConfig
from errors import RemoteConnectionError, RemoteDownloadError, RemoteUploadError

logger = logging.getLogger(__name__)
FILE_TRANSFER_CHUNK_SIZE = 8 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024


class SessionState(Enum):
    """Explicit lifecycle state for the managed remote MCP session."""

    CLOSED = "closed"
    READY = "ready"
    RECONNECT_REQUIRED = "reconnect_required"


def _iter_exceptions(exc: BaseException) -> list[BaseException]:
    """Flatten cause/context/ExceptionGroup trees safely without touching message text."""
    seen: set[int] = set()
    stack: list[BaseException] = [exc]
    found: list[BaseException] = []
    while stack:
        current = stack.pop()
        obj_id = id(current)
        if obj_id in seen:
            continue
        seen.add(obj_id)
        found.append(current)
        if isinstance(current, BaseExceptionGroup):
            stack.extend(reversed(current.exceptions))
        if current.__cause__ is not None:
            stack.append(current.__cause__)
        if current.__context__ is not None:
            stack.append(current.__context__)
    return found


def _safe_connection_error_message(exc: BaseException, *, action: str) -> str:
    """Map transport/HTTP failures to actionable, secret-free ForMesh3D diagnostics."""
    for item in _iter_exceptions(exc):
        if isinstance(item, httpx2.HTTPStatusError):
            status = item.response.status_code
            if status == 404:
                return (
                    f"Could not {action} the ForMesh3D MCP endpoint (HTTP 404). "
                    "On ForMesh3D, /mcp returns 404 when the endpoint path is wrong, "
                    "FORMESH_MCP_ENABLED is false, or the personal bearer token is invalid/rotated."
                )
            if status in {401, 403}:
                return (
                    f"ForMesh3D MCP endpoint rejected the bearer token (HTTP {status}). "
                    "Run `fm3d --token` to update it."
                )
            return f"Could not {action} the ForMesh3D MCP endpoint (HTTP {status})."
        if isinstance(item, httpx2.TimeoutException):
            return f"Timed out while trying to {action} the ForMesh3D MCP endpoint."
        if isinstance(item, httpx2.ConnectError):
            return f"Could not reach the ForMesh3D MCP endpoint while trying to {action}."
    return f"Could not {action} the ForMesh3D MCP endpoint ({type(exc).__name__})."


class RemoteMCPClient:
    """Owns one reusable remote session; uncertain tool calls are never replayed."""

    def __init__(self, config: BridgeConfig) -> None:
        self._config = config
        self._http_stack = AsyncExitStack()
        self._session_stack: AsyncExitStack | None = None
        self._http_client: httpx2.AsyncClient | None = None
        self._client: Client | None = None
        self._state = SessionState.CLOSED
        self._session_lock = asyncio.Lock()

    @property
    def state(self) -> SessionState:
        return self._state

    async def __aenter__(self) -> RemoteMCPClient:
        timeout = httpx2.Timeout(
            connect=self._config.connect_timeout,
            read=self._config.read_timeout,
            write=self._config.connect_timeout,
            pool=self._config.connect_timeout,
        )
        limits = httpx2.Limits(
            max_connections=self._config.max_concurrent_calls + 4,
            max_keepalive_connections=self._config.max_concurrent_calls + 2,
        )
        # Keep follow_redirects=False so MCP SDK enforces its same-origin redirect policy
        # and never leaks the Authorization Bearer header across origins.
        self._http_client = httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self._config.token}"},
            timeout=timeout,
            limits=limits,
            follow_redirects=False,
        )
        try:
            await self._http_stack.enter_async_context(self._http_client)
            async with self._session_lock:
                await self._open_session()
        except asyncio.CancelledError:
            self._state = SessionState.CLOSED
            try:
                await self._http_stack.aclose()
            except Exception:
                logger.warning("Failed to close remote MCP resources after cancelled startup")
            finally:
                self._http_client = None
                self._session_stack = None
                self._client = None
            raise
        except Exception as exc:
            self._state = SessionState.CLOSED
            try:
                await self._http_stack.aclose()
            except Exception:
                logger.warning("Failed to close remote MCP resources after startup failure")
            finally:
                self._http_client = None
                self._session_stack = None
                self._client = None
            raise RemoteConnectionError(
                _safe_connection_error_message(exc, action="initialize")
            ) from exc
        return self

    async def _open_session(self) -> None:
        if self._http_client is None:
            raise RemoteConnectionError("Remote MCP HTTP client is not initialized")
        stack = AsyncExitStack()
        transport = streamable_http_client(
            self._config.remote_url,
            http_client=self._http_client,
            max_sse_event_size=self._config.max_sse_event_size,
        )
        client = Client(transport, read_timeout_seconds=self._config.read_timeout)
        try:
            await stack.enter_async_context(client)
        except BaseException:
            # Preserve cancellation while releasing any partially entered resources.
            try:
                await stack.aclose()
            except Exception:
                logger.warning("Failed to close a partially initialized MCP session")
            raise
        self._session_stack = stack
        self._client = client
        self._state = SessionState.READY

    async def _ensure_session(self) -> Client:
        if self._state is SessionState.READY and self._client is not None:
            return self._client
        async with self._session_lock:
            if self._state is SessionState.READY and self._client is not None:
                return self._client
            if self._http_client is None:
                raise RemoteConnectionError("Remote MCP HTTP client is closed")
            if self._session_stack is not None:
                await self._session_stack.aclose()
                self._session_stack = None
                self._client = None
            try:
                await self._open_session()
            except Exception as exc:
                self._state = SessionState.RECONNECT_REQUIRED
                raise RemoteConnectionError(
                    _safe_connection_error_message(exc, action="reconnect to")
                ) from exc
            if self._client is None:
                self._state = SessionState.RECONNECT_REQUIRED
                raise RemoteConnectionError("Remote MCP session did not initialize")
            return self._client

    async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
        client = await self._ensure_session()
        try:
            return await client.list_tools(cursor=cursor, cache_mode="refresh")
        except (httpx2.HTTPError, OSError, TimeoutError):
            self._state = SessionState.RECONNECT_REQUIRED
            raise

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        client = await self._ensure_session()
        try:
            return await client.call_tool(name, arguments)
        except (httpx2.HTTPError, OSError, TimeoutError):
            # The remote server may have accepted the call before the connection failed.
            # Reconnect only before a later operation; never replay this call.
            self._state = SessionState.RECONNECT_REQUIRED
            raise

    async def upload_file(
        self,
        *,
        upload_path: str,
        upload_token: str,
        local_path: Any,
        expected_size: int,
    ) -> dict[str, Any]:
        """Stream one local file directly to the same-origin HTTPS upload endpoint."""
        parsed = urlsplit(self._config.remote_url)
        if parsed.scheme != "https" and parsed.hostname not in {
            "localhost", "127.0.0.1", "::1"
        }:
            raise RemoteUploadError("Direct file upload requires HTTPS")
        if (
            not upload_path.startswith("/api/v1/file-upload/direct/")
            or "?" in upload_path
            or "#" in upload_path
            or ".." in upload_path
        ):
            raise RemoteUploadError("Backend returned an invalid direct-upload path")
        if self._http_client is None:
            raise RemoteUploadError("Remote HTTP client is not initialized")

        path = Path(local_path)
        current_size = path.stat().st_size
        if current_size != expected_size or expected_size <= 0:
            raise RemoteUploadError(
                "Local file changed after upload authorization; start a new upload"
            )

        async def file_chunks():
            with path.open("rb") as handle:
                while chunk := await asyncio.to_thread(handle.read, FILE_TRANSFER_CHUNK_SIZE):
                    yield chunk

        origin = f"{parsed.scheme}://{parsed.netloc}"
        timeout = httpx2.Timeout(
            connect=self._config.connect_timeout,
            read=max(self._config.read_timeout, self._config.upload_timeout_seconds),
            write=self._config.upload_timeout_seconds,
            pool=self._config.connect_timeout,
        )
        try:
            async with self._http_client.stream(
                "PUT",
                f"{origin}{upload_path}",
                headers={
                    "Authorization": f"Bearer {upload_token}",
                    "Accept": "application/json",
                    "Content-Type": "application/octet-stream",
                    "Content-Length": str(expected_size),
                },
                content=file_chunks(),
                timeout=timeout,
            ) as response:
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > 64 * 1024:
                        raise RemoteUploadError("ForMesh3D returned an oversized upload response")
                    body.extend(chunk)
                try:
                    payload = json.loads(body) if body else {}
                except ValueError as exc:
                    raise RemoteUploadError("ForMesh3D returned invalid JSON after upload") from exc
                if response.is_error:
                    detail = payload.get("detail") if isinstance(payload, dict) else None
                    if (
                        not isinstance(detail, str)
                        or not detail.strip()
                        or "/" in detail
                        or "\\" in detail
                    ):
                        detail = f"backend rejected the upload (HTTP {response.status_code})"
                    raise RemoteUploadError(detail[:400])
                if not isinstance(payload, dict):
                    raise RemoteUploadError("ForMesh3D returned an invalid upload response")
                return payload
        except asyncio.CancelledError:
            raise
        except RemoteUploadError:
            raise
        except (httpx2.HTTPError, OSError, TimeoutError) as exc:
            raise RemoteUploadError(
                "Direct upload connection failed or timed out; its status may be unknown. "
                "Check the workspace before retrying."
            ) from exc

    async def download_file(
        self,
        *,
        download_path: str,
        local_path: Any,
        expected_size: int | None = None,
        expected_sha256: str | None = None,
    ) -> tuple[int, str]:
        """Stream a backend asset route to a local file in 8 MiB chunks.

        download_path may be a relative path (resolved against the MCP origin)
        or an absolute http/https URL (e.g. a backend download URL).
        """
        if download_path.startswith("http://") or download_path.startswith("https://"):
            full_url = download_path
        else:
            parsed = urlsplit(self._config.remote_url)
            if parsed.scheme != "https" and parsed.hostname not in {
                "localhost",
                "127.0.0.1",
                "::1",
            }:
                raise RemoteDownloadError("Direct file download requires HTTPS")
            if (
                not download_path.startswith("/api/v1/file-upload/download/")
                or "?" in download_path
                or "#" in download_path
                or ".." in download_path
            ):
                raise RemoteDownloadError("ForMesh3D returned an invalid download path")
            origin = f"{parsed.scheme}://{parsed.netloc}"
            full_url = f"{origin}{download_path}"
        if self._http_client is None:
            raise RemoteDownloadError("Remote HTTP client is not initialized")

        path = Path(local_path)
        if not path.parent.is_dir():
            raise RemoteDownloadError(
                "Download destination must be in an existing directory"
            )
        if path.exists():
            raise RemoteDownloadError(
                "Download destination already exists; choose a new path to avoid overwriting it"
            )
        max_bytes = MAX_DOWNLOAD_BYTES
        if expected_size is not None and (
            isinstance(expected_size, bool)
            or not isinstance(expected_size, int)
            or expected_size <= 0
            or expected_size > max_bytes
        ):
            raise RemoteDownloadError(
                "Asset size metadata is invalid or exceeds the local download limit"
            )
        if expected_sha256 is not None and (
            not isinstance(expected_sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", expected_sha256) is None
        ):
            raise RemoteDownloadError("Asset SHA-256 metadata is invalid")

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".fm3d-download-", suffix=".part", dir=path.parent
        )
        total_bytes = 0
        content_length: int | None = None
        digest = hashlib.sha256()
        content_type = "application/octet-stream"
        buffer = bytearray()
        timeout = httpx2.Timeout(
            connect=self._config.connect_timeout,
            read=self._config.read_timeout,
            write=self._config.connect_timeout,
            pool=self._config.connect_timeout,
        )
        try:
            with os.fdopen(descriptor, "wb") as output:
                async with self._http_client.stream(
                    "GET",
                    full_url,
                    headers={"Authorization": ""},
                    timeout=timeout,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        body_size = 0
                        async for chunk in response.aiter_bytes():
                            body_size += len(chunk)
                            if body_size >= 64 * 1024:
                                break
                        raise RemoteDownloadError(
                            f"ForMesh3D rejected the download (HTTP {response.status_code})"
                        )
                    raw_content_length = response.headers.get("content-length")
                    if raw_content_length is not None:
                        try:
                            content_length = int(raw_content_length)
                        except (TypeError, ValueError) as exc:
                            raise RemoteDownloadError(
                                "ForMesh3D returned an invalid Content-Length"
                            ) from exc
                        if content_length < 0 or content_length > max_bytes:
                            raise RemoteDownloadError("Asset exceeds the local download size limit")
                        if expected_size is not None and content_length != expected_size:
                            raise RemoteDownloadError(
                                "Download Content-Length does not match asset metadata"
                            )
                    content_type = response.headers.get(
                        "content-type", "application/octet-stream"
                    ).split(";", 1)[0]
                    async for chunk in response.aiter_bytes():
                        if not chunk:
                            continue
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise RemoteDownloadError("Asset exceeds the local download size limit")
                        if expected_size is not None and total_bytes > expected_size:
                            raise RemoteDownloadError("Downloaded bytes exceed asset metadata size")
                        digest.update(chunk)
                        view = memoryview(chunk)
                        offset = 0
                        while offset < len(view):
                            available = FILE_TRANSFER_CHUNK_SIZE - len(buffer)
                            end = min(offset + available, len(view))
                            buffer.extend(view[offset:end])
                            offset = end
                            if len(buffer) == FILE_TRANSFER_CHUNK_SIZE:
                                output.write(buffer)
                                buffer.clear()
                    if buffer:
                        output.write(buffer)

            if total_bytes <= 0:
                raise RemoteDownloadError("ForMesh3D returned an empty asset")
            if expected_size is not None and total_bytes != expected_size:
                raise RemoteDownloadError("Downloaded byte count does not match asset metadata")
            if content_length is not None and total_bytes != content_length:
                raise RemoteDownloadError("Downloaded byte count does not match Content-Length")
            if expected_sha256 is not None and not hmac.compare_digest(
                digest.hexdigest(), expected_sha256
            ):
                raise RemoteDownloadError("Downloaded asset failed SHA-256 integrity verification")

            # Hard-link publication is atomic and refuses to replace an existing destination.
            os.link(temporary_name, path)
            return total_bytes, content_type
        except asyncio.CancelledError:
            raise
        except RemoteDownloadError:
            raise
        except FileExistsError as exc:
            raise RemoteDownloadError(
                "Download destination already exists; no existing file was overwritten"
            ) from exc
        except (httpx2.HTTPError, OSError, TimeoutError) as exc:
            raise RemoteDownloadError(
                "File download failed or timed out; the incomplete file was removed."
            ) from exc
        finally:
            with suppress(FileNotFoundError):
                os.unlink(temporary_name)

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        try:
            async with self._session_lock:
                self._state = SessionState.CLOSED
                if self._session_stack is not None:
                    await self._session_stack.aclose()
                    self._session_stack = None
                self._client = None
        finally:
            self._http_client = None
            await self._http_stack.aclose()
