# ForMesh3D MCP Agent System Prompt & Implementation Tasks

## Overview
This document outlines the system prompt for AI agents using ForMesh3D MCP tools, and tracks implementation tasks for the agent integration.

---

## System Prompt Summary (Reference)

### 28 MCP Tools (Simplified Names)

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

**Support tools:** `upload_image`, `list_models`, `list_features`, `get_model_parameters`, `create_workspace`, `get_workspace`, `workflow_catalog`, `validate_workflow`, `run_workflow`, `get_workflow_run`, `cancel_workflow_run`, `get_job_status`, `get_operation_status`, `get_asset_metadata`, `get_asset_thumbnail`, `download_asset`, `backend_health`, `create_workspace`

---

## Core Rules (Agent Must Follow)

1. **NEVER hardcode model names** — always call `list_models(feature="<feature>")` first
2. **Always check `weights_available`** — if false, warn user and stop
3. **Always create workspace first** — `create_workspace` before any operation
4. **Use simple names in conversation, exact names in calls**
5. **Chain tools via `file_id`** for pipelines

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
    model_id: <selected by VRAM>
})
```

### Multi-step Pipeline (chained file_ids)
```python
# 1. Texture
tex = texture_mesh_tool({workspace_id, mesh_file_id, image_file_id})
# → returns file_id

# 2. Rig
rig = auto_rig_mesh_tool({workspace_id, mesh_file_id: tex.file_id})

# 3. Retopo
retopo = retopologize_mesh_tool({workspace_id, mesh_file_id: rig.file_id})
```

---

## Parameter Selection Rules

### For `generate` (image_to_3d)
| Parameter | Source |
|---|---|
| `model_id` | `list_models(feature="image_to_3d")` → pick by VRAM + `weights_available` |
| `polycount` | User specified or model's `default_parameters.target_polycount` |
| `retopo/texture/rig/refine` | User flags (default: false) |
| `texture_params` | `{material_style, texture_resolution}` if texture=true |
| `refine_params` | `{resolution, num_inference_steps, remove_background}` if refine=true |

### For `texture` (image_mesh_painting)
| Parameter | Source |
|---|---|
| `model_id` | `list_models(feature="image_mesh_painting")` by VRAM |
| `material_style` | User or "realistic" |
| `texture_resolution` | User or 2048 |

### For `rig` (auto_rig)
| Parameter | Source |
|---|---|
| `model_id` | `list_models(feature="auto_rig")` by VRAM |
| `faces_target_count` | User or default |

### For `retopo` (mesh_retopology)
| Parameter | Source |
|---|---|
| `model_id` | `list_models(feature="mesh_retopology")` (only triflow) |
| `quad_ratio` | User or 0.95 |
| `target_polycount` | User or model default |

### For `motion`
| Parameter | Default/Source |
|---|---|
| `checkpoint` | "ARDY-Core-RP-20FPS-Horizon40" |
| `duration` | User or 4s |
| `seed` | Random or user |
| `target_skeleton` | "core" or "g1" |
| `post_process` | true |
| `cfg_weight` | 2.0 |

---

## Error Handling Rules

| Situation | Action |
|---|---|
| `weights_available: false` | **Stop**, warn: "Model weights not installed. Download via backend." |
| VRAM insufficient | Suggest lighter model or warn |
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
- [x] Update `CAPABILITY_MATRIX.md` and docs
- [x] Remove unused `skills/` directory
- [x] Update `install.sh` (no auto-setup wizard)
- [x] All 52 tests passing

### 📋 Pending Implementation Tasks

#### High Priority
- [ ] **Agent System Prompt Integration** — Create the system prompt file for agents to consume
  - [ ] Write `AGENT_SYSTEM_PROMPT.md` with rules, tool mappings, decision logic
  - [ ] Include tool mapping table, decision logic, pipeline patterns, error handling
  - [ ] Place in repo where agents can read it (e.g., `docs/AGENT_SYSTEM_PROMPT.md`)

- [ ] **Tool Name Simplification** — Make tool names simpler in agent-facing docs
  - [ ] Map: `generate_mesh_tool` → `generate`, `retopologize_mesh_tool` → `retopo`, etc.
  - [ ] Update agent-facing documentation to use simple names
  - [ ] Keep actual tool calls exact, only simplify in conversation

- [ ] **Remove Hardcoded Model Names from Docs**
  - [ ] Replace hardcoded model IDs with "use `list_models(feature='...')`"
  - [ ] Update all skill/command docs to reference dynamic model selection
  - [ ] Add VRAM-based selection logic examples

#### Medium Priority
- [ ] **Pipeline Examples** — Add concrete pipeline examples to docs
  - [ ] "Generate car with texture + rig"
  - [ ] "Mesh → texture → rig → retopo" pipeline
  - [ ] "Generate motion from prompt" with all parameters

- [ ] **Error Handling Reference** — Quick reference card for agents
  - [ ] Common errors and resolutions
  - [ ] "weights_available: false" handling
  - [ ] VRAM insufficient handling
  - [ ] 404/422 error meanings

- [ ] **VRAM Selection Logic** — Document exact VRAM thresholds
  - [ ] Table: VRAM → Model for each feature
  - [ ] Fallback logic when preferred model unavailable

#### Low Priority
- [ ] **Agent Test Suite** — Automated tests for agent decision logic
  - [ ] Mock tool responses, verify agent selects correct tool
  - [ ] Test pipeline chaining logic
  - [ ] Test error handling paths

- [ ] **Multi-Agent Testing** — Verify multiple agents can work simultaneously
  - [ ] Test workspace isolation
  - [ ] Test concurrent workflow runs

- [ ] **Documentation Sync** — Keep all docs in sync
  - [ ] `CAPABILITY_MATRIX.md` ↔ actual tools
  - [ ] `AGENT_SYSTEM_PROMPT.md` ↔ actual tool signatures
  - [ ] `README.md` ↔ actual capabilities
