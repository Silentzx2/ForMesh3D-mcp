"""Bridge compatibility tests against the 30-tool ForMesh3D/dev contract snapshot."""

from __future__ import annotations

import json
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from config import BridgeConfig
from proxy_server import build_proxy_server
from tools import RemoteToolRegistry

# Schema snapshot from ForMesh3D/dev at 09b6072d43e2337455bb679469d5d2023ec76f9d.
# The bridge itself still discovers and forwards the live remote tools/list catalog.
FORMESH3D_TOOLS: tuple[Tool, ...] = (
    Tool(
        name="backend_health",
        description="Check whether the existing ForMesh3D FastAPI backend is reachable.",
        input_schema={"type": "object", "properties": {}},
    ),
    Tool(
        name="list_models",
        description="List configured models and backend-reported runtime readiness.",
        input_schema={
            "type": "object",
            "properties": {"feature": {"type": ["string", "null"]}},
        },
    ),
    Tool(
        name="get_model_parameters",
        description="Get the current backend parameter schema for one canonical model ID.",
        input_schema={
            "type": "object",
            "properties": {"model_id": {"type": "string"}},
            "required": ["model_id"],
        },
    ),
    Tool(
        name="list_features",
        description="List backend-supported feature groups and their model IDs.",
        input_schema={"type": "object", "properties": {}},
    ),
    Tool(
        name="get_resource_status",
        description="Read remote scheduler GPU capacity; this snapshot does not reserve resources.",
        input_schema={"type": "object", "properties": {}},
    ),
    Tool(
        name="get_job_status",
        description="Read a scheduler job by its canonical Job ID; does not start or cancel work.",
        input_schema={
            "type": "object",
            "properties": {"job_id": {"type": "string"}},
            "required": ["job_id"],
        },
    ),
    Tool(
        name="get_operation_status",
        description="Read the SQLite-backed workspace operation using its canonical Operation ID.",
        input_schema={
            "type": "object",
            "properties": {"operation_id": {"type": "string"}},
            "required": ["operation_id"],
        },
    ),
    Tool(
        name="get_workspace",
        description=(
            "Get workspace state, its assets, and recent operations without filesystem paths."
        ),
        input_schema={
            "type": "object",
            "properties": {"workspace_id": {"type": "string"}},
            "required": ["workspace_id"],
        },
    ),
    Tool(
        name="workflow_catalog",
        description="Read the backend workflow node catalog and supported node schemas.",
        input_schema={"type": "object", "properties": {}},
    ),
    Tool(
        name="list_workflows",
        description="List saved workflow definitions, optionally filtered by workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "workspace_id": {"type": ["string", "null"]},
                "limit": {"type": "integer", "default": 50},
            },
        },
    ),
    Tool(
        name="get_workflow",
        description="Read a saved workflow definition and its current revision.",
        input_schema={
            "type": "object",
            "properties": {"workflow_id": {"type": "string"}},
            "required": ["workflow_id"],
        },
    ),
    Tool(
        name="validate_workflow",
        description="Validate a workflow graph against the live backend catalog and workspace.",
        input_schema={
            "type": "object",
            "properties": {
                "definition": {"type": "object"},
                "workspace_id": {"type": ["string", "null"]},
                "runtime_inputs": {"type": ["object", "null"]},
                "require_model_weights": {"type": "boolean", "default": True},
            },
            "required": ["definition"],
        },
    ),
    Tool(
        name="run_workflow",
        description=(
            "Start a validated workflow asynchronously. "
            "Reuse the same idempotency_key for retries."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
                "workflow_id": {"type": ["string", "null"]},
                "definition": {"type": ["object", "null"]},
                "runtime_inputs": {"type": ["object", "null"]},
                "require_model_weights": {"type": "boolean", "default": True},
            },
            "required": ["workspace_id", "idempotency_key"],
        },
    ),
    Tool(
        name="list_workflow_runs",
        description="List recent workflow runs with bounded pagination.",
        input_schema={
            "type": "object",
            "properties": {
                "workspace_id": {"type": ["string", "null"]},
                "workflow_id": {"type": ["string", "null"]},
                "limit": {"type": "integer", "default": 50},
            },
        },
    ),
    Tool(
        name="get_workflow_run",
        description="Read the state and bounded attempt summaries for a workflow run.",
        input_schema={
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    ),
    Tool(
        name="cancel_workflow_run",
        description="Cancel a running workflow using the backend workflow state machine.",
        input_schema={
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    ),
    Tool(
        name="upload",
        description="Create a short-lived direct HTTPS upload ticket from file metadata.",
        input_schema={
            "type": "object",
            "properties": {
                "filename": {"type": "string"},
                "file_type": {"type": "string"},
                "file_size_bytes": {"type": "integer"},
                "workspace_id": {"type": ["string", "null"]},
            },
            "required": ["filename", "file_type", "file_size_bytes"],
        },
    ),
    Tool(
        name="upload_image",
        description="Deprecated compatibility alias for upload; use upload instead.",
        input_schema={
            "type": "object",
            "properties": {
                "filename": {"type": "string"},
                "file_type": {"type": "string"},
                "file_size_bytes": {"type": "integer"},
                "workspace_id": {"type": ["string", "null"]},
            },
            "required": ["filename", "file_type", "file_size_bytes"],
        },
    ),
    Tool(
        name="get_asset_metadata",
        description="Read canonical metadata for an uploaded or generated asset.",
        input_schema={
            "type": "object",
            "properties": {"file_id": {"type": "string"}},
            "required": ["file_id"],
        },
    ),
    Tool(
        name="get_asset_thumbnail",
        description="Retrieve a small asset thumbnail as Base64; output is capped at 5 MiB.",
        input_schema={
            "type": "object",
            "properties": {"file_id": {"type": "string"}},
            "required": ["file_id"],
        },
    ),
    Tool(
        name="download_asset",
        description="Return the existing backend download route for any available asset.",
        input_schema={
            "type": "object",
            "properties": {"file_id": {"type": "string"}},
            "required": ["file_id"],
        },
    ),
    Tool(
        name="create_workspace",
        description="Create a new workspace (idempotent).",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"name":{"type":["string","null"]}},
            "required":["workspace_id"]},
    ),
    Tool(
        name="generate_mesh_tool",
        description=(
            "Validate and enqueue image-to-3D plus requested optional stages; "
            "returns run_id."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "workspace_id": {"type": "string"},
                "image_file_id": {"type": "string"},
                "model_id": {"type": ["string", "null"]},
            "retopo": {"type": "boolean"}, "texture": {"type": "boolean"},
            "rig": {"type": "boolean"}, "refine": {"type": "boolean"},
            "parameters": {"type": ["object", "null"]},
            "retopo_model_id": {"type": ["string", "null"]},
            "texture_model_id": {"type": ["string", "null"]},
            "rig_model_id": {"type": ["string", "null"]},
            "refine_model_id": {"type": ["string", "null"]},
            "retopo_parameters": {"type": ["object", "null"]},
            "texture_parameters": {"type": ["object", "null"]},
            "rig_parameters": {"type": ["object", "null"]},
            "refine_parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "image_file_id"]},
    ),
    Tool(
        name="texture_mesh_tool",
        description="Validate and enqueue PBR texture painting; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "image_file_id": {"type": ["string", "null"]},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id"]},
    ),
    Tool(
        name="auto_rig_mesh_tool",
        description="Validate and enqueue auto-rigging; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id"]},
    ),
    Tool(
        name="retopologize_mesh_tool",
        description="Validate and enqueue retopology; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id"]},
    ),
    Tool(
        name="refine_mesh_tool",
        description="Validate and enqueue image-conditioned refinement; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "image_file_id": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id", "image_file_id"]},
    ),
    Tool(
        name="unwrap_uv_tool",
        description="Validate and enqueue UV unwrapping; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id"]},
    ),
    Tool(
        name="segment_mesh_tool",
        description="Validate and enqueue semantic segmentation; returns run_id.",
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "mesh_file_id": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]}},
            "required": ["workspace_id", "mesh_file_id"]},
    ),
    Tool(
        name="generate_motion_tool",
        description=(
            "Submit text-to-motion generation; returns scheduler job_id "
            "and optional operation_id."
        ),
        input_schema={"type": "object", "properties": {
            "workspace_id": {"type": "string"}, "prompt": {"type": "string"},
            "model_id": {"type": ["string", "null"]},
            "parameters": {"type": ["object", "null"]},
            "seed": {"type": ["integer", "null"]},
            "target_skeleton": {"type": ["string", "null"]},
            "target_bones": {"type": ["array", "null"], "items": {"type": "string"}},
            "input_asset_id": {"type": ["string", "null"]}},
            "required": ["workspace_id", "prompt"]},
    ),

)


class FastMCP3Result:
    """Mimics FastMCP 3.4.x result shape (2025-11-25 wire format, no resultType)."""

    def __init__(self, payload: dict[str, Any], *, is_error: bool = False) -> None:
        self._payload = payload
        self._is_error = is_error

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(self._payload)}],
            "isError": self._is_error,
            "structuredContent": self._payload,
        }


class MockForMesh3DRemote:
    """In-memory mock of ForMesh3D's remote MCP server."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self, *, cursor: str | None = None) -> ListToolsResult:
        if cursor is None:
            return ListToolsResult(tools=list(FORMESH3D_TOOLS[:10]), next_cursor="page2")
        return ListToolsResult(tools=list(FORMESH3D_TOOLS[10:]))

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self.calls.append((name, arguments))
        if name in {"upload", "upload_image"}:
            return FastMCP3Result({
                "upload_path": "/api/v1/file-upload/direct/" + "a" * 32,
                "upload_token": "ticket-secret",
                "file_size_bytes": arguments["file_size_bytes"],
            })
        if name == "backend_health":
            return FastMCP3Result({"status": "healthy"})
        if name == "get_resource_status":
            return FastMCP3Result({"available": True, "gpu_capacity": []})
        if name == "run_workflow":
            return FastMCP3Result(
                {
                    "run": {
                        "run_id": "run_001",
                        "workspace_id": arguments["workspace_id"],
                        "status": "queued",
                    },
                    "attempts": [],
                    "deduplicated": False,
                }
            )
        if name == "download_asset":
            file_id = arguments["file_id"]
            return FastMCP3Result(
                {
                    "file_id": file_id,
                    "filename": "mesh.glb",
                    "download_url": f"/api/v1/file-upload/download/{file_id}",
                    "file_size_mb": 0.01,
                    "file_size_bytes": len(b"mesh-binary"),
                    "sha256": __import__("hashlib").sha256(b"mesh-binary").hexdigest(),
                }
            )
        if name == "get_job_status":
            return CallToolResult(
                content=[TextContent(type="text", text="job_id has an invalid format")],
                is_error=True,
                result_type="complete",
            )
        if name == "create_workspace":
            return FastMCP3Result(
                {"workspace_id": arguments["workspace_id"], "name": arguments.get("name")}
            )
        if name == "generate_mesh_tool":
            return FastMCP3Result(
                {"file_id": "file_generated", "workspace_id": arguments["workspace_id"]}
            )
        raise AssertionError(f"Unexpected tool call: {name}")

    async def upload_file(
        self, *, upload_path: str, upload_token: str, local_path: Any, expected_size: int
    ) -> dict[str, Any]:
        from pathlib import Path
        assert upload_path.startswith("/api/v1/file-upload/direct/")
        assert upload_token == "ticket-secret"
        assert Path(local_path).stat().st_size == expected_size
        return {
            "file_id": "asset_uploaded",
            "asset_id": "asset_uploaded",
            "workspace_id": "ws_alpha",
        }

    async def download_file(
        self,
        *,
        download_path: str,
        local_path: Any,
        expected_size: int,
        expected_sha256: str,
    ) -> tuple[int, str]:
        from pathlib import Path
        assert download_path.startswith("/api/v1/file-upload/download/")
        assert expected_size == len(b"mesh-binary")
        assert expected_sha256 == __import__("hashlib").sha256(b"mesh-binary").hexdigest()
        Path(local_path).write_bytes(b"mesh-binary")
        return len(b"mesh-binary"), "model/gltf-binary"


@pytest.mark.asyncio
async def test_all_30_formesh3d_tools_are_discovered_and_forwarded(tmp_path: Any) -> None:
    remote = MockForMesh3DRemote()
    cfg = BridgeConfig(remote_url="https://studio.example/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, cfg)

    async with Client(server) as client:
        listing = await client.list_tools()
        assert len(listing.tools) == 30
        assert {item.name for item in listing.tools} == {t.name for t in FORMESH3D_TOOLS}

        by_name = {tool.name: tool for tool in listing.tools}
        generation = by_name["generate_mesh_tool"].input_schema["properties"]
        assert {
            "parameters", "retopo_model_id", "texture_model_id", "rig_model_id",
            "refine_model_id", "retopo_parameters", "texture_parameters",
            "rig_parameters", "refine_parameters",
        } <= set(generation)
        assert not {
            "available_vram_mb", "polycount", "texture_params", "refine_params",
        } & set(generation)
        motion = by_name["generate_motion_tool"].input_schema["properties"]
        assert {
            "model_id", "parameters", "seed", "target_skeleton",
            "target_bones", "input_asset_id",
        } <= set(motion)
        assert "checkpoint" not in motion
        for remote_tool in listing.tools:
            assert "available_vram_mb" not in remote_tool.input_schema.get("properties", {})

        upload_tool = by_name["upload"]
        legacy_upload_tool = by_name["upload_image"]
        assert upload_tool.input_schema["required"] == ["file_path"]
        assert legacy_upload_tool.input_schema["required"] == ["file_path"]
        assert by_name["download_asset"].input_schema["required"] == ["file_id", "destination_path"]
        assert "format" not in by_name["download_asset"].input_schema["properties"]
        source = tmp_path / "source.glb"
        source.write_bytes(b"glTF-mesh")
        upload_args = {"file_path": str(source), "workspace_id": "ws_alpha"}
        uploaded = await client.call_tool("upload", upload_args)
        assert uploaded.is_error is False
        assert uploaded.structured_content == {
            "file_id": "asset_uploaded",
            "asset_id": "asset_uploaded",
            "workspace_id": "ws_alpha",
        }
        assert remote.calls[-1] == ("upload", {
            "filename": "source.glb", "file_type": "mesh",
            "file_size_bytes": source.stat().st_size, "workspace_id": "ws_alpha",
        })

        legacy_uploaded = await client.call_tool(
            "upload_image",
            {"file_path": source.as_uri(), "workspace_id": "ws_alpha"},
        )
        assert legacy_uploaded.is_error is False
        assert legacy_uploaded.structured_content == uploaded.structured_content
        assert remote.calls[-1][0] == "upload"
        assert remote.calls[-1][1]["filename"] == "source.glb"

        health = await client.call_tool("backend_health", {})
        assert health.is_error is False
        assert health.structured_content == {"status": "healthy"}

        resources = await client.call_tool("get_resource_status", {})
        assert resources.is_error is False
        assert resources.structured_content == {"available": True, "gpu_capacity": []}

        wf = await client.call_tool(
            "run_workflow",
            {
                "workspace_id": "ws_alpha",
                "idempotency_key": "idem_key_12345678",
                "workflow_id": "wf_01",
            },
        )
        assert wf.is_error is False
        assert wf.structured_content == {
            "run": {"run_id": "run_001", "workspace_id": "ws_alpha", "status": "queued"},
            "attempts": [],
            "deduplicated": False,
        }

        workspace = await client.call_tool(
            "create_workspace", {"workspace_id": "ws_alpha", "name": "Agent Workspace"}
        )
        assert workspace.structured_content == {
            "workspace_id": "ws_alpha", "name": "Agent Workspace"
        }

        generated = await client.call_tool(
            "generate_mesh_tool",
            {"workspace_id": "ws_alpha", "image_file_id": "file_source"},
        )
        assert generated.structured_content == {
            "file_id": "file_generated", "workspace_id": "ws_alpha"
        }

        bad_job = await client.call_tool("get_job_status", {"job_id": "../bad"})
        assert bad_job.is_error is True
        assert "invalid format" in bad_job.content[0].text


@pytest.mark.asyncio
async def test_download_asset_streams_to_local_destination(tmp_path: Any) -> None:
    remote = MockForMesh3DRemote()
    cfg = BridgeConfig(remote_url="https://studio.example/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, cfg)
    destination = tmp_path / "mesh.glb"

    async with Client(server) as client:
        result = await client.call_tool(
            "download_asset",
            {"file_id": "file_10mb", "destination_path": str(destination)},
        )

    assert result.is_error is False
    assert destination.read_bytes() == b"mesh-binary"
    assert isinstance(result.structured_content, dict)
    assert result.structured_content["size_bytes"] == len(b"mesh-binary")
    assert result.structured_content["saved_to"] == str(destination.resolve())
