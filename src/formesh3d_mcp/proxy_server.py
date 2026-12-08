"""Low-level MCP server that forwards remote tools without reimplementing them."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from mcp.server import Server, ServerRequestContext
from mcp.types import (
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)

from formesh3d_mcp import __version__
from formesh3d_mcp.config import BridgeConfig
from formesh3d_mcp.errors import RemoteCatalogError
from formesh3d_mcp.tool_registry import RemoteToolRegistry

logger = logging.getLogger(__name__)


def _json_size(value: Any) -> int:
    return len(
        json.dumps(
            value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    )


def _safe_error(message: str) -> CallToolResult:
    return CallToolResult(
        content=[TextContent(type="text", text=message)],
        is_error=True,
        result_type="complete",
    )


def _normalize_result(remote_result: Any) -> CallToolResult:
    if not hasattr(remote_result, "model_dump"):
        raise ValueError("Remote MCP returned an untyped tool result")
    payload = remote_result.model_dump(mode="json", by_alias=True, exclude_none=True)
    if not isinstance(payload, dict):
        raise ValueError("Remote MCP returned a malformed tool result")
    known_keys: set[str] = set()
    for name, field_info in CallToolResult.model_fields.items():
        known_keys.add(name)
        if field_info.alias:
            known_keys.add(field_info.alias)
        if field_info.serialization_alias:
            known_keys.add(field_info.serialization_alias)
    unknown_keys = set(payload) - known_keys
    if unknown_keys:
        names = ", ".join(sorted(str(key) for key in unknown_keys)[:5])
        raise ValueError(f"Remote MCP result has unsupported fields: {names}")
    # 2025-era servers omit resultType; v2 expects complete for a normal result.
    payload.setdefault("resultType", "complete")
    return CallToolResult.model_validate(payload)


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
        except Exception as exc:
            logger.warning("Remote tool catalog refresh failed (%s)", type(exc).__name__)
            return _safe_error(
                "Could not refresh the ForMesh3D tool catalog. "
                "Check the remote endpoint and token."
            )
        if tool is None:
            return _safe_error(f"ForMesh3D does not currently expose a tool named {params.name!r}.")

        arguments = params.arguments or {}
        if not isinstance(arguments, dict):
            return _safe_error("Tool arguments must be a JSON object.")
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
            result = _normalize_result(remote_result)
            result_payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
            result_size = _json_size(result_payload)
            if result_size > config.max_result_bytes:
                return _safe_error(
                    "The remote tool result exceeded the local forwarding limit. "
                    "The ForMesh3D operation "
                    "may already have completed; check its job/workspace status before retrying."
                )
            return result
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Do not include exception text: HTTP/MCP errors can expose URLs or server details.
            logger.warning("Remote tool call failed (%s)", type(exc).__name__)
            return _safe_error(
                "The ForMesh3D remote call failed or timed out. "
                "Its execution status may be unknown; "
                "check the ForMesh3D job/workspace before retrying. "
                "This bridge does not replay tool calls."
            )

    return Server(
        "ForMesh3D MCP Bridge",
        version=__version__,
        instructions=(
            "Forward tools from the user's configured ForMesh3D MCP server. "
            "Tool names, schemas, and business logic are owned by the remote server. "
            "Do not assume a failed connection means a mutating remote operation was not accepted; "
            "verify its job or workspace before retrying."
        ),
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
