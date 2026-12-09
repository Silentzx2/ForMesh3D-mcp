---
name: formesh3d-endpoint
description: Change the ForMesh3D MCP endpoint
arguments:
  - name: url
    description: New endpoint URL (e.g., https://host/mcp or http://127.0.0.1:8765/mcp)
    required: true
---

# Agent Instructions - formesh3d-endpoint

## Step 1: Ask for new endpoint
"Please provide the new ForMesh3D MCP endpoint URL (e.g., https://your-host/mcp or http://127.0.0.1:8765/mcp)."

## Step 2: Validate URL format
- Must be a valid HTTP/HTTPS URL
- Should end with `/mcp` (Streamable HTTP endpoint)

## Step 3: Call fm3d --endpoint
```bash
fm3d --endpoint https://your-new-host/mcp
```

## Step 4: Verify
```bash
fm3d --status
```

# Strict Rules
- NEVER ask for token in chat
- URL must include `/mcp` path
- Validates endpoint by probing remote MCP server