"""STDIO application lifecycle."""

from __future__ import annotations

from mcp.server.stdio import stdio_server

from formesh3d_mcp.config import BridgeConfig
from formesh3d_mcp.proxy_server import build_proxy_server
from formesh3d_mcp.remote_client import RemoteMCPClient
from formesh3d_mcp.tool_registry import RemoteToolRegistry


async def run_stdio(config: BridgeConfig) -> None:
    """Connect once, expose the live remote catalog, and close all resources on exit."""
    async with RemoteMCPClient(config) as remote:
        registry = RemoteToolRegistry(remote, config.tool_cache_ttl)
        # Fail startup for an invalid token, unreachable endpoint, or unrepresentable schema.
        await registry.refresh()
        server = build_proxy_server(remote, registry, config)
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )
