"""One reusable authenticated Streamable HTTP MCP client."""

from __future__ import annotations

import asyncio
import logging
from contextlib import AsyncExitStack
from enum import Enum
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, ListToolsResult

from config import BridgeConfig
from errors import RemoteConnectionError

logger = logging.getLogger(__name__)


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
