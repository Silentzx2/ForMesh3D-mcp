# ForMesh3D MCP Agent System Prompt & Implementation Tasks

## Overview
This document outlines the system prompt for AI agents using ForMesh3D MCP tools, and tracks implementation tasks for the agent integration.

---

## System Prompt Summary (Reference)

### 28 MCP Tools (8 core operations + 20 support operations)

| Simple Name | Actual Tool | Purpose |
|---|---|---|
| **generate** | `generate_mesh_tool` | Image → 3D mesh (+ optional retopo/texture/rig/refine chain) |
| **texture** | `texture_mesh_tool` | Apply PBR texture to existing mesh |
| **rig** | `auto_rig_mesh_tool` | Auto-rig (skeleton + skinning weights) |
| **retopo** | `retopologize_mesh_tool` | Quad-dominant retopology (GLB output) |
| **refine** | `refine_mesh_tool` | Hi-res geometry refinement (needs mesh + image) |
| **unwrap** | `unwrap_uv_tool` | UV unwrapping + packing |
| **segment** | `segment_mesh_tool` | Semantic segmentation |
| **motion** | `generate_motion_tool` | Text → motion (ARDY) |

**Support tools (20):**
- Service/workspace: `backend_health`, `get_workspace`, `create_workspace`
- Discovery: `list_features`, `list_models`, `get_model_parameters`
- Jobs/operations: `get_job_status`, `get_operation_status`
- Workflows: `workflow_catalog`, `list_workflows`, `get_workflow`, `validate_workflow`, `run_workflow`, `list_workflow_runs`, `get_workflow_run`, `cancel_workflow_run`
- Assets: `upload_image`, `get_asset_metadata`, `get_asset_thumbnail`, `download_asset`

The bridge advertises canonical names from the live remote `tools/list` catalog at connection time. This list documents the reviewed ForMesh3D `dev` contract; it is not a second tool implementation.

---

## Core Rules (Agent Must Follow)

1. **NEVER hardcode model names** — always call `list_models(feature="<feature>")` first
2. **Always check `weights_available`** — if false, warn user and stop
3. **Workspace lifecycle** — reuse a supplied/existing workspace; create one only when a mutation needs it and none exists. Read-only discovery/status calls need no workspace.
4. **Use simple names in conversation, exact names in calls**
5. **Chain confirmed outputs only** — use a returned canonical `file_id` only after success; Job, Workflow Run, Operation, Asset and Workspace IDs are distinct.

---

## Decision Logic: User Request → Tool Selection

| User Says | Tool(s) to Call |
|---|---|
| "Generate X from image" | `generate` |
| "Generate X with texture" | `generate` with `texture=true` |
| "Generate X with retopo + texture" | `generate` with `retopo=true, texture=true` |
| "Texture this mesh" | `texture` (needs mesh_file_id + optional image_file_id) |
| "Rig this mesh" | `rig` (mesh_file_id required) |
| "Retopo this mesh" | `retopo` (mesh_file_id required) |
| "Refine mesh with image" | `refine` (mesh_file_id + image_file_id) |
| "Unwrap UV" | `unwrap` (mesh_file_id) |
| "Segment mesh" | `segment` (mesh_file_id) |
| "Generate motion from prompt" | `motion` |

---

## Pipeline Logic

### Single `generate` call (flags)
```python
generate_mesh_tool({
    workspace_id, image_file_id,
    retopo=True, texture=True, rig=True, refine=False,
    # Omit model_id by default; backend selects a ready model and owns GPU placement.
})
```

### Multi-step Pipeline (chained file_ids)
```python
# Each composite call completes its internal workflow before returning its output file_id.
tex = texture_mesh_tool({workspace_id, mesh_file_id, image_file_id})
rig = auto_rig_mesh_tool({workspace_id, mesh_file_id: tex.file_id})
retopo = retopologize_mesh_tool({workspace_id, mesh_file_id: rig.file_id})

# Check each result for success and a non-empty file_id before starting the next step.
# Never chain a queued/running job or an ID from a different ID namespace.
```

---

## Parameter Selection Rules

### For `generate` (image_to_3d)
| Parameter | Source |
|---|---|
| `model_id` | Omit by default; use `list_models` readiness metadata only when explicitly selecting a model |
| `polycount` | User specified or model's `default_parameters.target_polycount` |
| `retopo/texture/rig/refine` | User flags (default: false) |
| `texture_params` | `{material_style, texture_resolution}` if texture=true |
| `refine_params` | `{resolution, num_inference_steps, remove_background}` if refine=true |

### For `texture` (image_mesh_painting)
| Parameter | Source |
|---|---|
| `model_id` | Omit by default; use live readiness metadata only when explicitly selecting a model |
| `material_style` | User or "realistic" |
| `texture_resolution` | User or 2048 |

### For `rig` (auto_rig)
| Parameter | Source |
|---|---|
| `model_id` | Omit by default; use live readiness metadata only when explicitly selecting a model |
| `faces_target_count` | User or default |

### For `retopo` (mesh_retopology)
| Parameter | Source |
|---|---|
| `model_id` | Omit by default; select only from live ready models when explicitly needed |
| `quad_ratio` | User or 0.95 |
| `target_polycount` | User or model default |

### For `motion`
| Parameter | Default/Source |
|---|---|
| `checkpoint` | Omit by default; use backend default, never hardcode a checkpoint |
| `duration` | User value or backend default; follow live tool schema |
| `seed` | Random or user |
| `target_skeleton` | "core" or "g1" |
| `post_process` | true |
| `cfg_weight` | Omit unless requested or documented by live model parameters |

---

## Error Handling Rules

| Situation | Action |
|---|---|
| `weights_available: false` | **Stop** the path and report the backend readiness reason; do not force model execution. |
| Resource/readiness rejection | Report backend diagnostics; do not guess client-side VRAM thresholds or override scheduler placement. |
| `unwrap_uv_tool` fails | Check feature name is `uv_unwrapping` not `uv_unwrap` |
| `generate_motion` 404 | Use `/api/v1/motion` not `/motion` |
| `download_asset` >10MB | Returns `download_url` instead of Base64 |

---

## Implementation Tasks

### ✅ Completed (Already Done)
- [x] Fix `unwrap_uv_tool` feature name: `uv_unwrap` → `uv_unwrapping`
- [x] Fix `generate_motion_tool` endpoint: `/motion` → `/api/v1/motion`
- [x] Add `BackendError` import to `composite.py`
- [x] Implement full `generate_motion` parameters (duration, checkpoint, seed, target_skeleton, post_process, cfg_weight, num_denoising_steps, target_bones, input_asset_id)
- [x] Fix `create_workspace` race condition (storage tree before DB row)
- [x] Add `stateless_http=True` for multi-worker safety
- [x] Close partially initialized HTTP/MCP contexts on startup cancellation/failure and reset lifecycle state
- [x] Keep MCP bridge compatibility fixture aligned with all 28 canonical backend tool names
- [x] Update `CAPABILITY_MATRIX.md` and docs
- [x] Remove unused `skills/` directory
- [x] Update `install.sh` (no auto-setup wizard)
- [x] 52 tests passed during the previous implementation (historical result; current CI is authoritative)

### 📋 Pending Implementation Tasks

#### High Priority
- [x] **Agent System Prompt Integration** — `src/system_prompt.py` builds operating guidance and injects it through MCP `initialize.instructions` after the remote catalog is loaded.
  - [x] Include tool selection, readiness, ID semantics, pipelines, workflows, safe multi-tool orchestration and error handling.
  - [x] Insert current canonical tool names dynamically; full schemas remain owned by live `tools/list`.

- [x] **Tool Name Guidance** — Conversational aliases are for user-facing explanations only; MCP calls always use exact canonical live names.

- [x] **Remove Hardcoded Model/VRAM Assumptions** — Use current backend readiness metadata when selection is required; do not hardcode IDs or client-side VRAM thresholds. Backend scheduler owns placement.

#### Medium Priority
- [x] **Pipeline Guidance** — Prefer composite generation flags for requested stages; chain sequential operations only from confirmed completed asset IDs. Use validate/run/status for custom graphs.

- [x] **Error/Readiness Guidance** — Stop on missing weights or validation errors; surface safe diagnostics and use the status tool matching the canonical ID type.

- [x] **Resource Selection Policy** — No client-side VRAM thresholds or guessed fallbacks; backend owns resource placement and readiness.

#### Low Priority
- [x] **Agent Guidance Contract Tests** — Mock MCP tools and verify exact tool-name routing guidance, composite-vs-manual pipeline rules, readiness/error paths and status/ID safeguards. These test bridge-provided instructions and proxy behavior, not an external LLM's private reasoning.
- [x] **Multi-Agent Bridge Concurrency Test** — Two independent bridge/client instances submit workflow runs concurrently; tests verify workspace IDs and idempotency keys remain isolated end-to-end through the proxy.

- [ ] **Documentation Sync** — Keep all docs in sync
  - [ ] `CAPABILITY_MATRIX.md` ↔ actual tools
  - [x] `src/system_prompt.py` ↔ MCP initialize guidance; schemas remain live in `tools/list`
  