"""Dynamic, bounded proxy for the remote ForMesh3D tool catalog."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, cast

from mcp.types import ListToolsResult, Tool

from errors import RemoteCatalogError

logger = logging.getLogger(__name__)
_MAX_REMOTE_PAGES = 100
_MAX_REMOTE_TOOLS = 10_000
_LOCAL_PAGE_SIZE = 100


def dump_wire_payload(
    model: Any,
    *,
    error_cls: type[Exception] = RemoteCatalogError,
    label: str = "tool",
) -> dict[str, Any]:
    """Serialize a typed MCP protocol model to its JSON wire dictionary."""
    if not hasattr(model, "model_dump"):
        raise error_cls(f"Remote MCP returned a {label} that is not a typed protocol object")
    raw_payload: Any = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    if not isinstance(raw_payload, dict):
        raise error_cls(f"Remote MCP returned a malformed {label}")
    return cast(dict[str, Any], raw_payload)


def known_wire_keys(model_type: Any) -> set[str]:
    """Collect accepted field names and JSON aliases for a Pydantic protocol model."""
    keys: set[str] = set()
    fields: dict[str, Any] = model_type.model_fields
    for name, field_info in fields.items():
        keys.add(name)
        if field_info.alias:
            keys.add(field_info.alias)
        if field_info.serialization_alias:
            keys.add(field_info.serialization_alias)
    return keys


_LOCAL_UPLOAD_SCHEMA = {
    "type": "object",
    "properties": {
        "file_path": {
            "type": "string",
            "description": (
                "Absolute local path or file:// URI for a file accessible to this MCP client, "
                "including a locally materialized attachment."
            ),
        },
        "workspace_id": {"type": ["string", "null"]},
    },
    "required": ["file_path"],
}

_LOCAL_DOWNLOAD_SCHEMA = {
    "type": "object",
    "properties": {
        "file_id": {"type": "string"},
        "destination_path": {
            "type": "string",
            "description": "Local destination path or file:// URI; parent directory must exist.",
        },
        "format": {
            "type": "string",
            "description": "Convert mesh to this format (glb, obj, fbx, ply, stl, gltf, usdz)",
        },
    },
    "required": ["file_id", "destination_path"],
}


def _normalize_tool(remote_tool: Any) -> Tool:
    payload = dump_wire_payload(remote_tool, error_cls=RemoteCatalogError, label="tool definition")
    unknown_keys = set(payload) - known_wire_keys(Tool)
    if unknown_keys:
        names = ", ".join(sorted(str(key) for key in unknown_keys)[:5])
        raise RemoteCatalogError(
            f"Remote tool contains fields this bridge SDK cannot preserve: {names}"
        )
    try:
        tool = Tool.model_validate(payload)
    except Exception as exc:
        raise RemoteCatalogError(
            "Remote MCP returned a tool schema this bridge cannot represent"
        ) from exc
    if not tool.name.strip():
        raise RemoteCatalogError("Remote MCP returned an incomplete tool definition")
    if tool.name in {"upload", "upload_image"}:
        tool = tool.model_copy(update={
            "description": (
                "Upload an image or mesh from a local file path or file:// attachment URI. "
                "The bridge streams bytes directly over HTTPS when the server supports "
                "streamed uploads, otherwise it forwards the local path (server must share "
                "this filesystem). Bytes are not sent in MCP arguments."
            ),
            "input_schema": _LOCAL_UPLOAD_SCHEMA,
        })
    if tool.name == "download_asset":
        tool = tool.model_copy(update={
            "description": (
                "Download an asset to a local destination_path. The bridge streams bytes "
                "directly over HTTPS in 8 MiB chunks; file bytes are not sent through MCP."
            ),
            "input_schema": _LOCAL_DOWNLOAD_SCHEMA,
        })
    if tool.input_schema.get("type") != "object":
        raise RemoteCatalogError(f"Remote tool {tool.name!r} has a non-object input schema")
    return tool


class RemoteToolRegistry:
    """Fetches every remote page once, then serves local pages from a short-lived cache."""

    def __init__(self, remote: Any, cache_ttl: float) -> None:
        self._remote = remote
        self._cache_ttl = cache_ttl
        self._tools: tuple[Tool, ...] = ()
        self._by_name: dict[str, Tool] = {}
        self._remote_required: dict[str, set[str]] = {}
        self._loaded_at = 0.0
        self._loaded = False
        self._lock = asyncio.Lock()

    @property
    def tool_names(self) -> tuple[str, ...]:
        """Return canonical names from the last completed remote catalog refresh."""
        if not self._loaded:
            raise RemoteCatalogError("Remote tool catalog has not been loaded")
        return tuple(tool.name for tool in self._tools)

    def _is_fresh(self) -> bool:
        return self._loaded and (time.monotonic() - self._loaded_at) < self._cache_ttl

    async def refresh(
        self,
        *,
        force: bool = True,
        min_loaded_at: float | None = None,
    ) -> None:
        async with self._lock:
            if not force and self._is_fresh():
                return
            if min_loaded_at is not None and self._loaded and self._loaded_at > min_loaded_at:
                return
            tools: list[Tool] = []
            names: set[str] = set()
            remote_required: dict[str, set[str]] = {}
            cursor: str | None = None
            for _ in range(_MAX_REMOTE_PAGES):
                page = await self._remote.list_tools(cursor=cursor)
                for remote_tool in page.tools:
                    tool = _normalize_tool(remote_tool)
                    if tool.name in names:
                        raise RemoteCatalogError(
                            f"Remote MCP returned duplicate tool name {tool.name!r}"
                        )
                    names.add(tool.name)
                    tools.append(tool)
                    required = remote_tool.input_schema.get("required")
                    remote_required[tool.name] = {
                        str(item) for item in required or () if isinstance(item, str)
                    }
                    if len(tools) > _MAX_REMOTE_TOOLS:
                        raise RemoteCatalogError(
                            "Remote MCP tool catalog exceeded the safety limit"
                        )
                cursor = page.next_cursor
                if cursor is None:
                    break
            else:
                raise RemoteCatalogError(
                    "Remote MCP tool catalog exceeded the pagination safety limit"
                )
            self._tools = tuple(tools)
            self._by_name = {tool.name: tool for tool in tools}
            self._remote_required = remote_required
            self._loaded_at = time.monotonic()
            self._loaded = True
            logger.info("Loaded %d remote ForMesh3D tools", len(tools))

    async def _ensure_fresh(self) -> None:
        if not self._is_fresh():
            await self.refresh(force=False)

    async def list_page(self, cursor: str | None) -> ListToolsResult:
        await self._ensure_fresh()
        try:
            offset = int(cursor) if cursor is not None else 0
        except ValueError as exc:
            raise ValueError("Invalid local tools/list cursor") from exc
        if offset < 0 or offset > len(self._tools):
            raise ValueError("Invalid local tools/list cursor")
        end = min(offset + _LOCAL_PAGE_SIZE, len(self._tools))
        next_cursor = str(end) if end < len(self._tools) else None
        return ListToolsResult(tools=list(self._tools[offset:end]), next_cursor=next_cursor)

    async def resolve(self, name: str) -> Tool | None:
        await self._ensure_fresh()
        loaded_at = self._loaded_at
        tool = self._by_name.get(name)
        if tool is None:
            # A newly added remote tool may have appeared after the last local list.
            await self.refresh(force=True, min_loaded_at=loaded_at)
            tool = self._by_name.get(name)
        return tool

    def upload_requires_file_path(self, name: str) -> bool:
        """True when the remote server reads a server-side file_path instead of a ticket."""
        return "file_path" in self._remote_required.get(name, set())
