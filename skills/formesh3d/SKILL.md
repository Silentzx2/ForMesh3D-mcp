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

## Tool Catalog

The bridge exposes these MCP tools (exact list from remote `/mcp`):

- `list_models` — available models
- `generate_image` — text-to-image
- `edit_image` — image-to-image
- `upscale_image` — super-resolution
- `remove_background` — background removal
- `download_asset` — fetch generated file
- `health_check` — server health

## Agent Setup Flow (Non-Interactive)

```bash
# 1. Install (run once)
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# 2. Configure + register agent (example: opencode)
fm3d --setup --endpoint https://your-host/mcp --agent opencode

# 3. If token_source is "none", tell human:
#    "Add FORMESH_MCP_TOKEN=<token> to ~/.config/formesh3d/.env and restart your MCP client"

# 4. Restart the MCP client, then verify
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