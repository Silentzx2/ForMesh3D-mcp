from __future__ import annotations

import pytest
from mcp.types import ListToolsResult, Tool

from formesh3d_mcp.errors import RemoteCatalogError
from formesh3d_mcp.tool_registry import RemoteToolRegistry


def make_tool(name: str) -> Tool:
    return Tool(
        name=name,
        description=f"Remote {name} tool",
        input_schema={"type": "object", "properties": {"value": {"type": "string"}}},
    )


class PagedRemote:
    def __init__(self) -> None:
        self.calls: list[str | None] = []

    async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
        self.calls.append(cursor)
        if cursor is None:
            return ListToolsResult(tools=[make_tool("alpha")], next_cursor="next")
        return ListToolsResult(tools=[make_tool("beta")])


@pytest.mark.asyncio
async def test_registry_reads_all_remote_pages_and_resolves_tools() -> None:
    remote = PagedRemote()
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    alpha = await registry.resolve("alpha")
    beta = await registry.resolve("beta")
    assert remote.calls == [None, "next"]
    assert alpha is not None and beta is not None
    assert [tool.name for tool in (await registry.list_page(None)).tools] == ["alpha", "beta"]


@pytest.mark.asyncio
async def test_registry_refreshes_once_for_an_unknown_tool() -> None:
    remote = PagedRemote()
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    assert await registry.resolve("not-there") is None
    assert remote.calls == [None, "next", None, "next"]


@pytest.mark.asyncio
async def test_registry_rejects_duplicate_remote_names() -> None:
    class DuplicateRemote:
        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[make_tool("same"), make_tool("same")])

    registry = RemoteToolRegistry(DuplicateRemote(), cache_ttl=30)
    with pytest.raises(RemoteCatalogError, match="duplicate tool name"):
        await registry.refresh()


@pytest.mark.asyncio
async def test_registry_local_cursor_is_validated() -> None:
    registry = RemoteToolRegistry(PagedRemote(), cache_ttl=30)
    await registry.refresh()
    with pytest.raises(ValueError, match="Invalid local tools/list cursor"):
        await registry.list_page("not-a-number")
    with pytest.raises(ValueError, match="Invalid local tools/list cursor"):
        await registry.list_page("999")


@pytest.mark.asyncio
async def test_empty_catalog_is_cached_instead_of_refetched_each_call() -> None:
    class EmptyRemote:
        calls = 0

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            self.calls += 1
            return ListToolsResult(tools=[])

    remote = EmptyRemote()
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.list_page(None)
    await registry.list_page(None)
    assert remote.calls == 1
