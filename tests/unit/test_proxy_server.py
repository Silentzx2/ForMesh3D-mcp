from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

import proxy_server
from config import BridgeConfig
from errors import RemoteDownloadError
from proxy_server import (
    _download_route,
    _resolve_local_download_path,
    _resolve_local_upload_path,
    build_proxy_server,
    normalize_remote_result,
)
from system_prompt import build_system_prompt
from tools import RemoteToolRegistry


class LegacyCallResult:
    """A 2025-era result fixture without the v2 `resultType` field."""

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": "legacy response"}],
            "isError": False,
            "structuredContent": {"ok": True},
        }


def test_legacy_result_gets_current_default_result_type() -> None:
    result = normalize_remote_result(LegacyCallResult())

    assert result.result_type == "complete"
    assert result.content[0].text == "legacy response"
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
    assert local.content[0].text == "backend rejected request"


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
    assert result.content[0].text == "mesh ready"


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
    assert "status may be unknown" in result.content[0].text



@pytest.mark.asyncio
async def test_initialize_instructions_include_only_live_remote_tool_names() -> None:
    tool = Tool(name="remote_echo", input_schema={"type": "object", "properties": {}})

    class FakeRemote:
        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            return CallToolResult(content=[], result_type="complete")

    remote = FakeRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)

    assert server.instructions is not None
    assert server.instructions.endswith('["remote_echo"]' + chr(10))



def test_agent_guidance_covers_tool_selection_pipeline_and_error_contracts() -> None:
    prompt = build_system_prompt(
        [
            "generate_mesh_tool",
            "texture_mesh_tool",
            "auto_rig_mesh_tool",
            "retopologize_mesh_tool",
            "refine_mesh_tool",
            "unwrap_uv_tool",
            "segment_mesh_tool",
            "generate_motion_tool",
        ]
    )

    required_guidance = (
        "Call only exact canonical names",
        "FIRST-ATTEMPT ARGUMENTS",
        "get_asset_metadata with that exact value",
        "idempotency_key must be",
        "WORKFLOW GRAPH SHAPE",
        "PARALLEL AND SEQUENTIAL CALLS",
        "Batch independent discovery together",
        "Image-to-3D: generate_mesh_tool",
        "Existing mesh: texture_mesh_tool",
        "Text prompt to motion: generate_motion_tool",
        "validate_workflow before run_workflow",
        "operations sequential:",
        "Never blindly replay",
        "If weights are unavailable",
        "A successful transport response does not mean async work has completed",
        "return immediately after workflow submission with a canonical run_id",
        "Poll get_workflow_run(run_id)",
        "output_asset_id through get_workspace",
        "generate_motion_tool and the direct mesh tools generate_lods",
        "get_job_status(job_id)",
        "get_operation_status(operation_id)",
        "get_lod_profiles(), check_lod_capability(workspace_id, asset_id?)",
        "get_baked_map_route(workspace_id, operation_id, map_name)",
        "export_engine_package(workspace_id, source_asset_id",
    )
    for rule in required_guidance:
        assert rule in prompt, f"Missing agent guidance rule: {rule}"

    assert "Composite mesh calls wait for their workflow" not in prompt
    assert '"job_id" field containing their internal' not in prompt
    assert "omit its model_id" not in prompt


@pytest.mark.asyncio
async def test_two_agent_bridges_keep_workspaces_isolated_during_concurrent_runs() -> None:
    workflow_tool = Tool(
        name="run_workflow",
        input_schema={
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
            },
            "required": ["workspace_id", "idempotency_key"],
        },
    )

    class SharedBackend:
        def __init__(self) -> None:
            self.calls: list[dict[str, str]] = []

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[workflow_tool])

        async def call_tool(
            self, name: str, arguments: dict[str, Any]
        ) -> CallToolResult:
            assert name == "run_workflow"
            await asyncio.sleep(0.01)
            call = {
                "workspace_id": str(arguments["workspace_id"]),
                "idempotency_key": str(arguments["idempotency_key"]),
            }
            self.calls.append(call)
            return CallToolResult(
                content=[TextContent(type="text", text="workflow accepted")],
                result_type="complete",
                structured_content={
                    "run_id": call["idempotency_key"],
                    "workspace_id": call["workspace_id"],
                },
            )

    class RemoteView:
        def __init__(self, backend: SharedBackend) -> None:
            self.backend = backend

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return await self.backend.list_tools(cursor=cursor)

        async def call_tool(
            self, name: str, arguments: dict[str, Any]
        ) -> CallToolResult:
            return await self.backend.call_tool(name, arguments)

    backend = SharedBackend()
    remote_a = RemoteView(backend)
    remote_b = RemoteView(backend)
    config_a = BridgeConfig(remote_url="https://example.test/mcp", token="a" * 48)
    config_b = BridgeConfig(remote_url="https://example.test/mcp", token="b" * 48)
    registry_a = RemoteToolRegistry(remote_a, cache_ttl=30)
    registry_b = RemoteToolRegistry(remote_b, cache_ttl=30)
    await asyncio.gather(registry_a.refresh(), registry_b.refresh())
    server_a = build_proxy_server(remote_a, registry_a, config_a)
    server_b = build_proxy_server(remote_b, registry_b, config_b)

    async with Client(server_a) as agent_a, Client(server_b) as agent_b:
        result_a, result_b = await asyncio.gather(
            agent_a.call_tool(
                "run_workflow",
                {"workspace_id": "workspace_alpha", "idempotency_key": "run_alpha"},
            ),
            agent_b.call_tool(
                "run_workflow",
                {"workspace_id": "workspace_beta", "idempotency_key": "run_beta"},
            ),
        )

    assert result_a.structured_content == {
        "run_id": "run_alpha",
        "workspace_id": "workspace_alpha",
    }
    assert result_b.structured_content == {
        "run_id": "run_beta",
        "workspace_id": "workspace_beta",
    }
    assert len(backend.calls) == 2
    assert {call["workspace_id"] for call in backend.calls} == {
        "workspace_alpha",
        "workspace_beta",
    }
    assert {call["idempotency_key"] for call in backend.calls} == {
        "run_alpha",
        "run_beta",
    }


def test_live_tool_purpose_map_and_scenario_playbooks_are_catalog_scoped() -> None:
    names = [
        "backend_health",
        "list_features",
        "list_models",
        "get_model_parameters",
        "get_resource_status",
        "get_workspace",
        "create_workspace",
        "upload",
        "upload_image",
        "get_asset_metadata",
        "get_asset_thumbnail",
        "download_asset",
        "get_job_status",
        "get_operation_status",
        "workflow_catalog",
        "list_workflows",
        "get_workflow",
        "validate_workflow",
        "run_workflow",
        "list_workflow_runs",
        "get_workflow_run",
        "cancel_workflow_run",
        "generate_mesh_tool",
        "texture_mesh_tool",
        "auto_rig_mesh_tool",
        "retopologize_mesh_tool",
        "refine_mesh_tool",
        "unwrap_uv_tool",
        "segment_mesh_tool",
        "generate_motion_tool",
    ]
    prompt = build_system_prompt(names)

    assert "LIVE TOOL PURPOSE MAP" in prompt
    for name in names:
        assert f"- {name}:" in prompt, f"Missing purpose guidance for {name}"
    assert "SCENARIO: IMAGE -> 3D MESH" in prompt
    assert "SCENARIO: TEXT -> MOTION" in prompt
    assert "SCENARIO: CUSTOM WORKFLOW GRAPH" in prompt
    assert "output_asset_id" in prompt
    assert "Asset ID" in prompt
    assert "ask for a valid ID if none" in prompt
    assert "do not fabricate one" in prompt
    assert "omit workspace_id; upload makes a new" in prompt
    assert "download_asset(file_id, destination_path)" in prompt
    assert prompt.endswith(json.dumps(tuple(sorted(names)), separators=(",", ":")) + "\n")


def test_tool_purpose_map_and_scenarios_exclude_unavailable_tools() -> None:
    prompt = build_system_prompt(["upload", "generate_mesh_tool"])

    assert "- upload:" in prompt
    assert "- generate_mesh_tool:" in prompt
    assert "- get_workflow_run:" not in prompt
    assert "SCENARIO: IMAGE -> 3D MESH" not in prompt
    assert "SCENARIO PLAYBOOKS\nNo complete playbook" in prompt


def test_local_upload_path_accepts_file_uri(tmp_path: Any) -> None:
    source = tmp_path / "source.png"
    source.write_bytes(b"image")
    assert _resolve_local_upload_path(source.as_uri()) == source.resolve()


def test_local_upload_path_rejects_remote_uri() -> None:
    with pytest.raises(ValueError, match="Only local filesystem"):
        _resolve_local_upload_path("https://example.test/image.png")


def test_local_upload_path_rejects_directories(tmp_path: Any) -> None:
    with pytest.raises(ValueError, match="regular file"):
        _resolve_local_upload_path(str(tmp_path))


def test_local_download_path_accepts_file_uri_and_rejects_remote_uri(tmp_path: Any) -> None:
    destination = tmp_path / "scene.glb"
    assert _resolve_local_download_path(destination.as_uri()) == destination.resolve()
    with pytest.raises(ValueError, match="Only local filesystem"):
        _resolve_local_download_path("https://example.test/scene.glb")


@pytest.mark.asyncio
async def test_download_asset_streams_to_local_destination(tmp_path: Any) -> None:
    tool = Tool(
        name="download_asset",
        description="Download an asset by file_id.",
        input_schema={
            "type": "object",
            "properties": {"file_id": {"type": "string"}},
            "required": ["file_id"],
        },
    )

    class FakeRemote:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, Any]]] = []

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            self.calls.append((name, arguments))
            return CallToolResult(
                content=[TextContent(type="text", text="download route ready")],
                result_type="complete",
                structured_content={
                    "file_id": "file_123",
                    "filename": "scene.glb",
                    "download_url": (
                        "http://127.0.0.1:7842/api/v1/file-upload/download/file_123"
                    ),
                    "file_size_bytes": len(b"mesh-data"),
                    "sha256": __import__("hashlib").sha256(b"mesh-data").hexdigest(),
                },
            )

        async def download_file(
            self,
            *,
            download_path: str,
            local_path: Any,
            expected_size: int,
            expected_sha256: str,
        ) -> tuple[int, str]:
            from pathlib import Path
            assert download_path == "/api/v1/file-upload/download/file_123"
            Path(local_path).write_bytes(b"mesh-data")
            return len(b"mesh-data"), "model/gltf-binary"

    remote = FakeRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)
    destination = tmp_path / "scene.glb"

    async with Client(server) as client:
        listing = await client.list_tools()
        download_tool = next(item for item in listing.tools if item.name == "download_asset")
        assert download_tool.input_schema["required"] == ["file_id", "destination_path"]
        result = await client.call_tool(
            "download_asset",
            {"file_id": "file_123", "destination_path": str(destination)},
        )

    assert remote.calls == [("download_asset", {"file_id": "file_123"})]
    assert destination.read_bytes() == b"mesh-data"
    assert result.is_error is False
    assert isinstance(result.structured_content, dict)
    assert result.structured_content["saved_to"] == str(destination.resolve())
    assert result.structured_content["size_bytes"] == len(b"mesh-data")


def test_download_route_accepts_relative_and_absolute_backend_urls() -> None:
    expected = "/api/v1/file-upload/download/file_123"
    assert _download_route(expected, "file_123") == expected
    assert (
        _download_route(f"http://127.0.0.1:7842{expected}", "file_123") == expected
    )
    # Host is ignored on purpose: the bridge always fetches the configured MCP origin.
    assert _download_route(f"https://evil.test{expected}", "file_123") == expected


@pytest.mark.parametrize(
    "download_url",
    (
        "http://user:pass@host/api/v1/file-upload/download/file_123",
        "https://host/api/v1/file-upload/download/file_123?format=glb",
        "https://host/api/v1/file-upload/download/other",
        "/api/v1/file-upload/download/file_123/../../other",
        "",
    ),
)
def test_download_route_rejects_unsafe_urls(download_url: str) -> None:
    with pytest.raises(RemoteDownloadError, match="invalid download route"):
        _download_route(download_url, "file_123")


async def test_upload_passes_local_path_when_remote_reads_file_path(tmp_path: Any) -> None:
    tool = Tool(
        name="upload",
        description="Upload a server-local file.",
        input_schema={
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "workspace_id": {"type": ["string", "null"]},
            },
            "required": ["file_path"],
        },
    )

    class FakeRemote:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, Any]]] = []

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            self.calls.append((name, arguments))
            return CallToolResult(
                content=[TextContent(type="text", text="uploaded")],
                result_type="complete",
                structured_content={
                    "file_id": "file_uploaded",
                    "asset_id": "asset_uploaded",
                    "workspace_id": "ws_1",
                },
            )

    source = tmp_path / "image.png"
    source.write_bytes(b"image")
    remote = FakeRemote()
    config = BridgeConfig(remote_url="http://127.0.0.1:7842/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)

    async with Client(server) as client:
        result = await client.call_tool(
            "upload", {"file_path": str(source), "workspace_id": "ws_1"}
        )

    assert result.is_error is False
    assert remote.calls == [
        ("upload", {"file_path": str(source.resolve()), "workspace_id": "ws_1"})
    ]


async def test_upload_path_mode_streams_to_remote_mcp_route(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    tool = Tool(
        name="upload",
        description="Upload a server-local file.",
        input_schema={
            "type": "object",
            "properties": {"file_path": {"type": "string"}},
            "required": ["file_path"],
        },
    )

    class FakeRemote:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, Any]]] = []

        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            self.calls.append((name, arguments))
            raise AssertionError("remote endpoint must not receive a local path")

    captured: dict[str, Any] = {}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict[str, str]:
            return {"file_id": "f1", "asset_id": "a1", "workspace_id": "w1"}

    class FakeAsyncClient:
        def __init__(self, **kwargs: Any) -> None:
            captured["timeout"] = kwargs.get("timeout")

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(
            self,
            url: str,
            *,
            headers: dict[str, str],
            files: dict[str, tuple[str, Any, str]],
            data: dict[str, Any],
        ) -> FakeResponse:
            captured.update(url=url, headers=headers, data=data)
            filename, handle, content_type = files["file"]
            captured["file"] = (filename, handle.read(), content_type)
            return FakeResponse()

    monkeypatch.setattr(proxy_server.httpx, "AsyncClient", FakeAsyncClient)
    source = tmp_path / "image.png"
    source.write_bytes(b"image")
    remote = FakeRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)

    async with Client(server) as client:
        result = await client.call_tool("upload", {"file_path": str(source)})

    assert result.is_error is False
    assert remote.calls == []
    assert captured["url"] == "https://example.test/upload"
    assert captured["headers"] == {"Authorization": "Bearer " + "t" * 48}
    assert captured["file"] == ("image.png", b"image", "application/octet-stream")
    assert captured["data"] == {}



@pytest.mark.asyncio
async def test_download_rejects_missing_sha256_metadata(
    tmp_path: Any,
) -> None:
    tool = Tool(
        name="download_asset",
        description="Download an asset by file_id.",
        input_schema={
            "type": "object",
            "properties": {"file_id": {"type": "string"}},
            "required": ["file_id"],
        },
    )

    class FakeRemote:
        async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            assert name == "download_asset"
            return CallToolResult(
                content=[TextContent(type="text", text="download route ready")],
                result_type="complete",
                structured_content={
                    "file_id": "file_123",
                    "filename": "scene.glb",
                    "download_url": "/api/v1/file-upload/download/file_123",
                    "file_size_bytes": 9,
                },
            )

        async def download_file(self, **_kwargs: Any) -> tuple[int, str]:
            raise AssertionError("download must not start without SHA-256 metadata")

    remote = FakeRemote()
    config = BridgeConfig(remote_url="https://example.test/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, config)
    destination = tmp_path / "scene.glb"

    async with Client(server) as client:
        result = await client.call_tool(
            "download_asset",
            {"file_id": "file_123", "destination_path": str(destination)},
        )

    assert result.is_error is True
    assert "missing or invalid SHA-256 metadata" in result.content[0].text
    assert not destination.exists()
