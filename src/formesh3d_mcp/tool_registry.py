"""Dynamic, bounded proxy for the remote ForMesh3D tool catalog."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, cast

from mcp.types import ListToolsResult, Tool

from formesh3d_mcp.errors import RemoteCatalogError

logger = logging.getLogger(__name__)
_MAX_REMOTE_PAGES = 100
_MAX_REMOTE_TOOLS = 10_000
_LOCAL_PAGE_SIZE = 100


def _wire_payload(model: Any) -> dict[str, Any]:
    if not hasattr(model, "model_dump"):
        raise RemoteCatalogError("Remote MCP returned a tool that is not a typed protocol object")
    raw_payload: Any = model.model_dump(mode="json", by_alias=True, exclude_none=True)
    if not isinstance(raw_payload, dict):
        raise RemoteCatalogError("Remote MCP returned a malformed tool definition")
    payload = cast(dict[str, Any], raw_payload)
    return payload


def _known_wire_keys(model_type: Any) -> set[str]:
    keys: set[str] = set()
    fields: dict[str, Any] = model_type.model_fields
    for name, field_info in fields.items():
        keys.add(name)
        if field_info.alias:
            keys.add(field_info.alias)
        if field_info.serialization_alias:
            keys.add(field_info.serialization_alias)
    return keys


def _normalize_tool(remote_tool: Any) -> Tool:
    payload = _wire_payload(remote_tool)
    unknown_keys = set(payload) - _known_wire_keys(Tool)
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
        self._loaded_at = 0.0
        self._loaded = False
        self._lock = asyncio.Lock()

    async def refresh(self) -> None:
        async with self._lock:
            tools: list[Tool] = []
            names: set[str] = set()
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
            self._loaded_at = time.monotonic()
            self._loaded = True
            logger.info("Loaded %d remote ForMesh3D tools", len(tools))

    async def _ensure_fresh(self) -> None:
        if not self._loaded or time.monotonic() - self._loaded_at >= self._cache_ttl:
            await self.refresh()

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
        tool = self._by_name.get(name)
        if tool is None:
            # A newly added remote tool may have appeared after the last local list.
            await self.refresh()
            tool = self._by_name.get(name)
        return tool
