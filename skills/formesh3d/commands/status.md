---
name: formesh3d-status
description: Check ForMesh3D MCP bridge configuration status
---

Run `fm3d --status` and report the result to the user.

The output is JSON with:
- `configured` — true if endpoint + token are both present
- `endpoint` — the remote Streamable HTTP URL
- `token_source` — "env" | "file" | "keyring" | "none"
- `env_file` — path to the human-editable .env file
- `version` — installed bridge version

If `configured` is false or `token_source` is "none", guide the user to:
1. Run `fm3d --setup --endpoint <URL> --agent <their-client>` if endpoint missing
2. Add `FORMESH_MCP_TOKEN=<token>` to the shown `env_file` if token missing
3. Restart their MCP client
4. Re-run `fm3d --status` to verify