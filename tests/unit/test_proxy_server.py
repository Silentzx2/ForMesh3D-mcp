from __future__ import annotations

from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from formesh3d_mcp.config import BridgeConfig
from formesh3d_mcp.proxy_server import build_proxy_server, normalize_remote_result
from formesh3d_mcp.tool_registry import RemoteToolRegistry


class LegacyCallResult:
    """A 2025-era result fixture without the v2 resultType field."""

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": "legacy response"}],
            "isError": False,
            "structuredContent": {"ok": True},
        }


def first_text(result: CallToolResult) -> str:
    for block in result.content:
        if isinstance(block, TextContent):
            return block.text
    raise AssertionError("Expected a text content block")


def test_legacy_result_gets_current_default_result_type() -> None:
    result = normalize_remote_result(LegacyCallResult())
    assert result.result_type == "complete"
    assert first_text(result) == "legacy response"
    assert result.structured_content == {"ok": True}


def test_remote_error_flag_and_structured_data_are_preserved() -> None:
    remote = CallToolResult(
        content=[TextContent(type="text", text="backend rejected request")],
        is_error=True,
        result_type="complete",
        structured_content={"error_code": "invalid_input"},
    )
    local = normalize_remote_result(remote)
    assert local.is_error is True
    assert local.structured_content == {"error_code": "invalid_input"}
    assert first_text(local) == "backend rejected request"


@pytest.mark.asyncio
async def test_proxy_exposes_remote_schema_and_forwards_call_once() -> None:
    tool = Tool(
        name="remote_echo",
        description="Remote echo operation",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    )

    class FakeRemote:
        def __init__(self) -> None:
            self.call_count = 0
            self.arguments: dict[str, Any] | None = None

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            assert cursor is None
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            assert name == "remote_echo"
            self.call_count += 1
            self.arguments = arguments
            return CallToolResult(
                content=[TextContent(type="text", text=arguments["text"])],
                result_type="complete",
                structured_content={"echo": arguments["text"]},
            )

    remote = FakeRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)

    async with Client(server) as client:
        listing = await client.list_tools()
        result = await client.call_tool("remote_echo", {"text": "mesh ready"})

    assert [item.name for item in listing.tools] == ["remote_echo"]
    assert remote.call_count == 1
    assert remote.arguments == {"text": "mesh ready"}
    assert result.structured_content == {"echo": "mesh ready"}
    assert first_text(result) == "mesh ready"


@pytest.mark.asyncio
async def test_uncertain_failure_is_reported_without_replaying_call() -> None:
    tool = Tool(name="submit", input_schema={"type": "object", "properties": {}})

    class UncertainRemote:
        call_count = 0

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            self.call_count += 1
            raise TimeoutError("connection dropped after request write")

    remote = UncertainRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)
    async with Client(server) as client:
        result = await client.call_tool("submit", {})

    assert remote.call_count == 1
    assert result.is_error is True
    assert "status may be unknown" in first_text(result)
