---
name: formesh3d-rotate-token
description: Rotate the personal ForMesh3D MCP token
arguments:
  - name: token
    description: New personal token (optional; if omitted, human adds to .env)
    required: false
  - name: agent
    description: Re-register with agent after rotation
    required: false
---

Run:

```bash
fm3d --token {{#if token}}{{token}}{{else}}<human pastes to .env>{{/if}} {{#if agent}}--agent {{agent}}{{/if}}
```

If token is provided: validates, probes remote, saves to keyring/file, optionally re-registers agent.

If token is omitted: prints the `.env` path and tells the human to add `FORMESH_MCP_TOKEN=<new-token>` there, then restart their MCP client.

Never ask for or echo the token in chat.