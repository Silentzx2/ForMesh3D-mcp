"""End-to-end compatibility tests mirroring all 28 ForMesh3D remote MCP tools."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from config import BridgeConfig
from proxy_server import build_proxy_server
from tools import RemoteToolRegistry

# Exact tool catalog exposed by ForMesh3D-dev/mcp/formesh-mcp/src/server.py + tools/*.py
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
        name="upload_image",
        description="Upload a bounded PNG/JPEG/WebP image through the existing file-upload API.",
        input_schema={
            "type": "object",
            "properties": {
                "filename": {"type": "string"},
                "image_base64": {"type": "string"},
                "workspace_id": {"type": ["string", "null"]},
            },
            "required": ["filename", "image_base64"],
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
        description=(
            "Download an asset only when it is at most 10 MiB; "
            "larger files need an external download path."
        ),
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
        description="Generate mesh with optional retopo/texture/rig/refine.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"image_file_id":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "retopo":{"type":"boolean"},"texture":{"type":"boolean"},"rig":{"type":"boolean"},
            "refine":{"type":"boolean"},"polycount":{"type":["integer","null"]},
            "texture_params":{"type":["object","null"]},"refine_params":{"type":["object","null"]}},
            "required":["workspace_id","image_file_id"]},
    ),
    Tool(
        name="texture_mesh_tool",
        description="Apply PBR texture to an existing mesh.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "image_file_id":{"type":["string","null"]},"model_id":{"type":["string","null"]},
            "available_vram_mb":{"type":["integer","null"]},
            "material_style":{"type":"string","default":"realistic"},
            "texture_resolution":{"type":"integer","default":2048}},
            "required":["workspace_id","mesh_file_id"]},
    ),
    Tool(
        name="auto_rig_mesh_tool",
        description="Auto-rig mesh.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "faces_target_count":{"type":["integer","null"]},"top_k":{"type":["integer","null"]},
            "top_p":{"type":["number","null"]},"temperature":{"type":["number","null"]},
            "repetition_penalty":{"type":["number","null"]},"num_beams":{"type":["integer","null"]},
            "use_skeleton":{"type":["boolean","null"]},"use_transfer":{"type":["boolean","null"]},
            "use_postprocess":{"type":["boolean","null"]}},
            "required":["workspace_id","mesh_file_id"]},
    ),
    Tool(
        name="retopologize_mesh_tool",
        description="Retopologize mesh.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "quad_ratio":{"type":"number","default":0.95},
            "target_polycount":{"type":["integer","null"]}},
            "required":["workspace_id","mesh_file_id"]},
    ),
    Tool(
        name="refine_mesh_tool",
        description="Refine mesh geometry with an image.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "image_file_id":{"type":"string"},"model_id":{"type":["string","null"]},
            "available_vram_mb":{"type":["integer","null"]},
            "resolution":{"type":"integer","default":1024},
            "num_inference_steps":{"type":"integer","default":25},
            "remove_background":{"type":"boolean","default":False}},
            "required":["workspace_id","mesh_file_id","image_file_id"]},
    ),
    Tool(
        name="unwrap_uv_tool",
        description="Unwrap and pack mesh UVs.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "distortion_threshold":{"type":"number","default":1.25},
            "pack_method":{"type":"string","default":"blender"}},
            "required":["workspace_id","mesh_file_id"]},
    ),
    Tool(
        name="segment_mesh_tool",
        description="Segment a mesh into semantic parts.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"mesh_file_id":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "num_parts":{"type":"integer","default":8},
            "method":{"type":"string","default":"semantic"}},
            "required":["workspace_id","mesh_file_id"]},
    ),
    Tool(
        name="generate_motion_tool",
        description="Generate motion from a text prompt.",
        input_schema={"type":"object","properties":{
            "workspace_id":{"type":"string"},"prompt":{"type":"string"},
            "model_id":{"type":["string","null"]},"available_vram_mb":{"type":["integer","null"]},
            "duration":{"type":["number","null"]},"checkpoint":{"type":["string","null"]},
            "seed":{"type":["integer","null"]},"target_skeleton":{"type":"string","default":"core"},
            "post_process":{"type":"boolean","default":True},"cfg_weight":{"type":["number","null"]},
            "num_denoising_steps":{"type":["integer","null"]},
            "target_bones":{"type":["array","null"],"items":{"type":"string"}},
            "input_asset_id":{"type":["string","null"]}},
            "required":["workspace_id","prompt"]},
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
        if name == "backend_health":
            return FastMCP3Result({"status": "healthy"})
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
            # 10 MiB binary -> ~13.33 MiB Base64 -> ~26.7 MiB JSON (text + structured).
            raw = b"\x00" * (10 * 1024 * 1024)
            return FastMCP3Result(
                {
                    "file_id": arguments["file_id"],
                    "filename": "mesh.glb",
                    "content_type": "model/gltf-binary",
                    "size_bytes": len(raw),
                    "data_base64": base64.b64encode(raw).decode("ascii"),
                }
            )
        if name == "get_job_status":
            return CallToolResult(
                content=[TextContent(type="text", text="job_id has an invalid format")],
                is_error=True,
                result_type="complete",
            )
        if name == "create_workspace":
            return FastMCP3Result({"workspace_id": arguments["workspace_id"], "name": arguments.get("name")})
        if name == "generate_mesh_tool":
            return FastMCP3Result({"file_id": "file_generated", "workspace_id": arguments["workspace_id"]})
        raise AssertionError(f"Unexpected tool call: {name}")


@pytest.mark.asyncio
async def test_all_28_formesh3d_tools_are_discovered_and_forwarded() -> None:
    remote = MockForMesh3DRemote()
    cfg = BridgeConfig(remote_url="https://studio.example/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, cfg)

    async with Client(server) as client:
        listing = await client.list_tools()
        assert len(listing.tools) == 28
        assert {item.name for item in listing.tools} == {t.name for t in FORMESH3D_TOOLS}

        health = await client.call_tool("backend_health", {})
        assert health.is_error is False
        assert health.structured_content == {"status": "healthy"}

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
async def test_10mib_download_asset_fits_default_32mib_forwarding_limit() -> None:
    remote = MockForMesh3DRemote()
    cfg = BridgeConfig(remote_url="https://studio.example/mcp", token="t" * 48)
    registry = RemoteToolRegistry(remote, cache_ttl=30)
    await registry.refresh()
    server = build_proxy_server(remote, registry, cfg)

    async with Client(server) as client:
        result = await client.call_tool("download_asset", {"file_id": "file_10mb"})

    assert result.is_error is False
    assert isinstance(result.structured_content, dict)
    assert result.structured_content["size_bytes"] == 10 * 1024 * 1024
