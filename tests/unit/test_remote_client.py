from __future__ import annotations

import asyncio
from typing import Any

import httpx2
import pytest
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

import remote_client
from config import BridgeConfig
from errors import RemoteConnectionError
from remote_client import RemoteMCPClient, SessionState, _safe_connection_error_message


def _make_config() -> BridgeConfig:
    return BridgeConfig(
        remote_url="https://studio.example/mcp",
        token="s" * 48,
        max_result_bytes=32 * 1024 * 1024,
        max_sse_event_size=32 * 1024 * 1024,
    )


def test_http_404_error_explains_formesh3d_hidden_auth_contract() -> None:
    request = httpx2.Request("POST", "https://studio.example/mcp")
    response = httpx2.Response(404, request=request, json={"detail": "Not Found"})
    exc = httpx2.HTTPStatusError("Not Found", request=request, response=response)

    message = _safe_connection_error_message(exc, action="initialize")

    assert "HTTP 404" in message
    assert "FORMESH_MCP_ENABLED" in message
    assert "bearer token" in message.lower()


def test_http_404_nested_in_exception_group_is_detected() -> None:
    request = httpx2.Request("POST", "https://studio.example/mcp")
    response = httpx2.Response(404, request=request)
    inner = httpx2.HTTPStatusError("Not Found", request=request, response=response)
    grouped = ExceptionGroup("transport failed", [inner])

    message = _safe_connection_error_message(grouped, action="initialize")

    assert "HTTP 404" in message


@pytest.mark.asyncio
async def test_client_disables_cross_origin_redirects_and_forwards_sse_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_http_kwargs: dict[str, Any] = {}
    captured_transport_kwargs: dict[str, Any] = {}

    class FakeAsyncClient:
        def __init__(self, **kwargs: Any) -> None:
            captured_http_kwargs.update(kwargs)

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeClient:
        def __init__(self, transport: Any, *, read_timeout_seconds: float) -> None:
            self.transport = transport
            self.read_timeout_seconds = read_timeout_seconds

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def list_tools(
            self, *, cursor: str | None = None, cache_mode: str = "refresh"
        ) -> ListToolsResult:
            return ListToolsResult(tools=[])

    def fake_streamable_http_client(url: str, **kwargs: Any) -> object:
        captured_transport_kwargs["url"] = url
        captured_transport_kwargs.update(kwargs)
        return object()

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", fake_streamable_http_client)

    cfg = _make_config()
    async with RemoteMCPClient(cfg) as client:
        assert client.state is SessionState.READY
        await client.list_tools()

    assert client.state is SessionState.CLOSED
    assert captured_http_kwargs["follow_redirects"] is False
    assert captured_http_kwargs["headers"] == {"Authorization": f"Bearer {cfg.token}"}
    assert captured_transport_kwargs["url"] == cfg.remote_url
    assert captured_transport_kwargs["max_sse_event_size"] == 32 * 1024 * 1024


@pytest.mark.asyncio
async def test_concurrent_reconnects_open_only_one_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    open_count = 0

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> FakeClient:
            nonlocal open_count
            await asyncio.sleep(0.02)
            open_count += 1
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def list_tools(
            self, *, cursor: str | None = None, cache_mode: str = "refresh"
        ) -> ListToolsResult:
            return ListToolsResult(
                tools=[Tool(name="backend_health", input_schema={"type": "object"})]
            )

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            return CallToolResult(
                content=[TextContent(type="text", text=name)],
                result_type="complete",
            )

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    async with RemoteMCPClient(_make_config()) as client:
        assert open_count == 1
        # Simulate transport failure marking reconnect required.
        client._state = SessionState.RECONNECT_REQUIRED
        results = await asyncio.gather(*(client.call_tool("backend_health", {}) for _ in range(6)))

    assert open_count == 2
    assert len(results) == 6


@pytest.mark.asyncio
async def test_call_tool_transport_error_marks_reconnect_without_replaying(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def call_tool(self, _name: str, _arguments: dict[str, Any]) -> CallToolResult:
            nonlocal calls
            calls += 1
            raise httpx2.ReadTimeout("timed out after POST")

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    async with RemoteMCPClient(_make_config()) as client:
        with pytest.raises(httpx2.ReadTimeout):
            await client.call_tool("run_workflow", {"workspace_id": "ws_1"})
        assert calls == 1
        assert client.state is SessionState.RECONNECT_REQUIRED


@pytest.mark.asyncio
async def test_init_404_raises_safe_remote_connection_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FailingClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> FailingClient:
            request = httpx2.Request("POST", "https://studio.example/mcp")
            response = httpx2.Response(404, request=request)
            raise httpx2.HTTPStatusError("Not Found", request=request, response=response)

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FailingClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    with pytest.raises(RemoteConnectionError, match="HTTP 404"):
        async with RemoteMCPClient(_make_config()):
            pass



@pytest.mark.asyncio
async def test_initialization_cancellation_closes_http_client_and_resets_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = False

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            nonlocal closed
            closed = True

    class CancelledClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> CancelledClient:
            raise asyncio.CancelledError

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", CancelledClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    client = RemoteMCPClient(_make_config())
    with pytest.raises(asyncio.CancelledError):
        await client.__aenter__()

    assert closed is True
    assert client.state is SessionState.CLOSED
    assert client._http_client is None
    assert client._session_stack is None
    assert client._client is None



@pytest.mark.asyncio
async def test_http_client_entry_cancellation_resets_session_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class CancelledAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> CancelledAsyncClient:
            raise asyncio.CancelledError

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", CancelledAsyncClient)

    client = RemoteMCPClient(_make_config())
    with pytest.raises(asyncio.CancelledError):
        await client.__aenter__()

    assert client.state is SessionState.CLOSED
    assert client._http_client is None
    assert client._session_stack is None
    assert client._client is None
