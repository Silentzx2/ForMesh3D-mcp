---
name: formesh3d-setup
description: Configure ForMesh3D MCP bridge and register with an AI agent
arguments:
  - name: endpoint
    description: Streamable HTTP endpoint (e.g., https://host/mcp)
    required: true
  - name: agent
    description: Target AI agent (opencode, claude, cursor, antigravity, windsurf, gemini, claude-desktop)
    required: false
  - name: token
    description: Personal MCP token (optional; if omitted, human adds to .env)
    required: false
---

Run the non-interactive setup:

```bash
fm3d --setup --endpoint {{endpoint}} {{#if agent}}--agent {{agent}}{{/if}} {{#if token}}--token {{token}}{{/if}}
```

This will:
1. Validate the endpoint format
2. Probe the remote MCP server
3. Save endpoint to config (and token if provided)
4. Register `fm3d` in the agent's MCP config (merged, .bak kept)
5. Install slash commands and skills for that agent
6. Print next steps

If token is not provided, the output will tell the human to add `FORMESH_MCP_TOKEN=<token>` to `~/.config/formesh3d/.env` and restart their MCP client.