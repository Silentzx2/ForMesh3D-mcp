# ForMesh3D MCP Bridge — Agent Skill

This skill documents the ForMesh3D local STDIO bridge for AI agents (OpenCode, Claude Code, Cursor, Antigravity, Windsurf, Gemini CLI, Claude Desktop).

## Quick Reference

| Command | Purpose |
|---|---|
| `fm3d` | Start the MCP bridge (STDIO) |
| `fm3d --status` | JSON status: configured, endpoint, token_source, version |
| `fm3d --setup --endpoint URL --token TOKEN --agent NAME` | Non-interactive full setup |
| `fm3d --setup --endpoint URL --agent NAME` | Setup endpoint + register agent (token via .env) |
| `fm3d --endpoint URL --token TOKEN` | Update endpoint + token |
| `fm3d --agent NAME` | Register bridge in MCP client config |
| `fm3d --install-skills [--agent NAME]` | Install skills & slash commands |
| `fm3d --update` | Git fetch + rebuild from managed checkout |
| `fm3d --reinstall` | Force rebuild from current source |
| `fm3d --uninstall` | Remove everything |

## Credential Resolution Order

1. Process environment: `FORMESH_MCP_URL`, `FORMESH_MCP_TOKEN`
2. Config file: `~/.config/formesh3d/.env` (owner-only, human-edited)
3. OS keyring / `~/.config/formesh3d/token` (written by wizard)

**Never** ask the user for the token in chat. The human pastes it into `<config dir>/.env`:
```
FORMESH_MCP_TOKEN=<your-personal-token>
```

## Composite Agent Tools (v1.1.0+)

These tools wrap multi-step workflows into single agent calls:

| Tool | Purpose | Key Parameters |
|---|---|---|
| `generate_mesh_tool` | Image-to-3D with optional retopo/texture/rig/refine | `workspace_id`, `image_file_id`, `model_id?`, `retopo?`, `texture?`, `rig?`, `refine?`, `polycount?` |
| `texture_mesh_tool` | Apply PBR texture to existing mesh | `workspace_id`, `mesh_file_id`, `image_file_id?`, `model_id?`, `material_style?`, `texture_resolution?` |
| `auto_rig_mesh_tool` | Auto-rigging (skeleton + skinning) | `workspace_id`, `mesh_file_id`, `model_id?`, `faces_target_count?` |
| `retopologize_mesh_tool` | Quad-dominant retopology | `workspace_id`, `mesh_file_id`, `model_id?`, `quad_ratio?`, `target_polycount?` |
| `refine_mesh_tool` | Hi-res geometry refinement | `workspace_id`, `mesh_file_id`, `image_file_id`, `model_id?`, `resolution?` |
| `unwrap_uv_tool` | UV unwrapping | `workspace_id`, `mesh_file_id`, `model_id?`, `distortion_threshold?`, `pack_method?` |
| `segment_mesh_tool` | Semantic segmentation | `workspace_id`, `mesh_file_id`, `model_id?`, `num_parts?`, `method?` |
| `generate_motion_tool` | Motion synthesis from text | `workspace_id`, `prompt`, `model_id?`, `duration?`, `checkpoint?` |

## Agent Decision Logic (Auto-Handled)

The agent will:

1. **Check VRAM** → call `list_models` with feature, check `vram_requirement` per model
2. **Select model** → pick best model that fits available VRAM
3. **Validate weights** → if `weights_available` is false, warn and stop
4. **Ask post-processing** → retopo? texture? rig? refine? (one at a time)
5. **Call composite tool** → handles workflow build → validate → run → poll → download
6. **Return** → `{file_id, download_url, thumbnail_url, mime_type, metadata, job_id, model_used, warnings}`

## Slash Commands (install via `fm3d --install-skills --agent NAME`)

- `formesh3d-generate` — Generate 3D mesh from image
- `formesh3d-texture` — Apply PBR texture to mesh
- `formesh3d-rig` — Auto-rig mesh
- `formesh3d-retopo` — Retopologize mesh
- `formesh3d-refine` — Refine mesh geometry
- `formesh3d-unwrap` — UV unwrap mesh
- `formesh3d-segment` — Segment mesh parts
- `formesh3d-motion` — Generate motion from text
- `formesh3d-status` — Check bridge status
- `formesh3d-setup` — Non-interactive setup
- `formesh3d-rotate-token` — Token rotation

## Agent Setup Flow (Non-Interactive)

```bash
# 1. Install (run once)
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# 2. Configure + register agent (example: opencode)
fm3d --setup --endpoint https://your-host/mcp --agent opencode

# 3. Install skills & slash commands
fm3d --install-skills --agent opencode

# 4. If token_source is "none", tell human:
#    "Add FORMESH_MCP_TOKEN=<token> to ~/.config/formesh3d/.env and restart your MCP client"

# 5. Restart MCP client, then verify
fm3d --status
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `configured: false` | Run `--setup` with `--endpoint` |
| `token_source: none` | Human adds token to `.env`, restart client |
| Connection refused | Check endpoint URL, server reachable |
| `uv not found` | Re-run installer or `curl ... \| bash` |
| Skills not loading | Run `fm3d --install-skills --agent NAME` |
| Model weights missing | Install weights via ForMesh3D backend |
| VRAM insufficient | Agent suggests lighter model |