"""STDIO application lifecycle."""

from __future__ import annotations

from mcp.server.stdio import stdio_server

from config import BridgeConfig
from proxy_server import build_proxy_server
from remote_client import RemoteMCPClient
from tools import RemoteToolRegistry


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
