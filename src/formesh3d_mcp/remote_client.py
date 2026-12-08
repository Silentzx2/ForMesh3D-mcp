"""One reusable authenticated Streamable HTTP MCP client."""

from __future__ import annotations

import logging
from contextlib import AsyncExitStack
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult

from formesh3d_mcp.config import BridgeConfig
from formesh3d_mcp.errors import RemoteConnectionError

logger = logging.getLogger(__name__)


class RemoteMCPClient:
    """Owns one reusable remote session; uncertain tool calls are never replayed."""

    def __init__(self, config: BridgeConfig) -> None:
        self._config = config
        self._http_stack = AsyncExitStack()
        self._session_stack: AsyncExitStack | None = None
        self._http_client: httpx2.AsyncClient | None = None
        self._client: Client | None = None
        self._reconnect_required = False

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
        self._http_client = httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {self._config.token}"},
            timeout=timeout,
            limits=limits,
            follow_redirects=True,
        )
        await self._http_stack.enter_async_context(self._http_client)
        try:
            await self._open_session()
        except Exception as exc:
            await self._http_stack.aclose()
            raise RemoteConnectionError(
                f"Could not initialize the ForMesh3D MCP endpoint ({type(exc).__name__})"
            ) from exc
        return self

    async def _open_session(self) -> None:
        if self._http_client is None:
            raise RemoteConnectionError("Remote MCP HTTP client is not initialized")
        stack = AsyncExitStack()
        transport = streamable_http_client(self._config.remote_url, http_client=self._http_client)
        client = Client(transport, read_timeout_seconds=self._config.read_timeout)
        try:
            await stack.enter_async_context(client)
        except Exception:
            await stack.aclose()
            raise
        self._session_stack = stack
        self._client = client
        self._reconnect_required = False

    async def _ensure_session(self) -> Client:
        if self._client is not None and not self._reconnect_required:
            return self._client
        if self._session_stack is not None:
            await self._session_stack.aclose()
            self._session_stack = None
            self._client = None
        try:
            await self._open_session()
        except Exception as exc:
            raise RemoteConnectionError(
                f"Could not reconnect to the ForMesh3D MCP endpoint ({type(exc).__name__})"
            ) from exc
        if self._client is None:
            raise RemoteConnectionError("Remote MCP session did not initialize")
        return self._client

    async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
        client = await self._ensure_session()
        try:
            return await client.list_tools(cursor=cursor, cache_mode="refresh")
        except httpx2.HTTPError:
            self._reconnect_required = True
            raise

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        client = await self._ensure_session()
        try:
            return await client.call_tool(name, arguments)
        except httpx2.HTTPError:
            # The remote server may have accepted the call before the connection failed.
            # Reconnect only before a later operation; never replay this call.
            self._reconnect_required = True
            raise

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        try:
            if self._session_stack is not None:
                await self._session_stack.aclose()
                self._session_stack = None
        finally:
            self._client = None
            await self._http_stack.aclose()
