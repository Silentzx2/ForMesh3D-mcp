from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

import remote_client
from config import BridgeConfig
from errors import RemoteConnectionError, RemoteDownloadError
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


@pytest.mark.asyncio
async def test_direct_upload_streams_file_with_single_use_ticket(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    captured: dict[str, Any] = {}

    class FakeResponse:
        status_code = 200
        is_error = False

        async def aiter_bytes(self):
            yield b'{"file_id":"f1","asset_id":"a1","workspace_id":"w1"}'

    class StreamContext:
        async def __aenter__(self):
            async for chunk in captured["content"]:
                captured["chunk_sizes"].append(len(chunk))
                captured["body"].extend(chunk)
            return FakeResponse()

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        def stream(self, method: str, url: str, **kwargs: Any):
            captured.update(kwargs)
            captured["method"] = method
            captured["url"] = url
            captured["body"] = bytearray()
            captured["chunk_sizes"] = []
            return StreamContext()

    class FakeClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    source = tmp_path / "model.glb"
    source.write_bytes(b"x" * (remote_client.FILE_TRANSFER_CHUNK_SIZE + 3))
    async with RemoteMCPClient(_make_config()) as client:
        result = await client.upload_file(
            upload_path="/api/v1/file-upload/direct/" + "a" * 32,
            upload_token="one-time-ticket",
            local_path=source,
            expected_size=source.stat().st_size,
        )

    assert result["asset_id"] == "a1"
    assert captured["method"] == "PUT"
    assert captured["url"] == "https://studio.example/api/v1/file-upload/direct/" + "a" * 32
    assert captured["headers"]["Authorization"] == "Bearer one-time-ticket"
    assert captured["headers"]["Content-Length"] == str(source.stat().st_size)
    assert captured["chunk_sizes"] == [remote_client.FILE_TRANSFER_CHUNK_SIZE, 3]
    assert bytes(captured["body"]) == source.read_bytes()


@pytest.mark.asyncio
async def test_download_streams_to_local_file_in_8mib_chunks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    captured: dict[str, Any] = {}
    payload = b"m" * (remote_client.FILE_TRANSFER_CHUNK_SIZE + 7)

    class FakeResponse:
        status_code = 200
        headers = {
            "content-type": "model/gltf-binary",
            "content-length": str(len(payload)),
        }

        async def aiter_bytes(self) -> AsyncIterator[bytes]:
            yield payload

    class StreamContext:
        async def __aenter__(self) -> FakeResponse:
            return FakeResponse()

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeAsyncClient:
        def __init__(self, **kwargs: Any) -> None:
            captured["client_headers"] = kwargs.get("headers")

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        def stream(self, method: str, url: str, **kwargs: Any) -> StreamContext:
            captured.update(method=method, url=url, kwargs=kwargs)
            return StreamContext()

    class FakeClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    destination = tmp_path / "scene.glb"
    async with RemoteMCPClient(_make_config()) as client:
        size_bytes, content_type = await client.download_file(
            download_path="/api/v1/file-upload/download/file_123",
            local_path=destination,
            expected_size=len(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(),
        )

    assert captured["method"] == "GET"
    assert captured["url"] == "https://studio.example/api/v1/file-upload/download/file_123"
    assert captured["client_headers"] == {"Authorization": "Bearer " + "s" * 48}
    assert "headers" not in captured["kwargs"]
    assert size_bytes == len(payload)
    assert content_type == "model/gltf-binary"
    assert destination.read_bytes() == payload
    assert {path.name for path in tmp_path.iterdir()} == {"scene.glb"}

@pytest.mark.asyncio
async def test_download_does_not_overwrite_existing_file(tmp_path: Any) -> None:
    destination = tmp_path / "existing.glb"
    destination.write_bytes(b"keep-existing-content")

    client = RemoteMCPClient(_make_config())
    client._http_client = object()

    with pytest.raises(RemoteDownloadError, match="already exists"):
        await client.download_file(
            download_path="/api/v1/file-upload/download/file_123",
            local_path=destination,
            expected_size=1,
            expected_sha256=hashlib.sha256(b"x").hexdigest(),
        )

    assert destination.read_bytes() == b"keep-existing-content"



@pytest.mark.parametrize(
    ("size_delta", "digest_source", "error"),
    [
        (0, b"expected-different-content", "SHA-256"),
        (1, b"integrity-payload", "byte count"),
    ],
)
@pytest.mark.asyncio
async def test_download_integrity_failure_never_publishes_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
    size_delta: int,
    digest_source: bytes,
    error: str,
) -> None:
    payload = b"integrity-payload"

    class FakeResponse:
        status_code = 200
        headers = {"content-type": "model/gltf-binary"}

        async def aiter_bytes(self) -> AsyncIterator[bytes]:
            yield payload

    class StreamContext:
        async def __aenter__(self) -> FakeResponse:
            return FakeResponse()

        async def __aexit__(self, *_args: Any) -> None:
            return None

    class FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        def stream(self, *_args: Any, **_kwargs: Any) -> StreamContext:
            return StreamContext()

    class FakeClient:
        def __init__(self, _transport: Any, *, read_timeout_seconds: float) -> None:
            pass

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

    monkeypatch.setattr(remote_client.httpx2, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(remote_client, "Client", FakeClient)
    monkeypatch.setattr(remote_client, "streamable_http_client", lambda *_a, **_kw: object())

    destination = tmp_path / "corrupt.glb"
    async with RemoteMCPClient(_make_config()) as client:
        with pytest.raises(RemoteDownloadError, match=error):
            await client.download_file(
                download_path="/api/v1/file-upload/download/file_123",
                local_path=destination,
                expected_size=len(payload) + size_delta,
                expected_sha256=hashlib.sha256(digest_source).hexdigest(),
            )

    assert not destination.exists()
    assert list(tmp_path.glob(".fm3d-download-*.part")) == []
