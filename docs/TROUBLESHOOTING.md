# Troubleshooting

## Setup cannot access the keyring

The setup wizard uses a supported OS credential manager when one exists (GNOME Keyring/Secret Service or KWallet on Linux, macOS Keychain, Windows Credential Manager). If none is available, it saves the bearer token to a `token` file in the owner-only config directory (`0600` on POSIX) and prints a warning. Delete that file, or use `FORMESH_MCP_TOKEN`, if you do not want the token on disk.

**To force keyring usage on headless Linux:**
```bash
# Ensure a Secret Service daemon is running (GNOME Keyring or KWallet)
# For systemd user session:
systemctl --user start gnome-keyring-daemon
# Or install and start kwalletd5
```

## Endpoint validation fails

Use the full Streamable HTTP URL, normally `https://your-server.example/mcp`. URL query strings, fragments, embedded credentials and non-loopback plain HTTP are rejected. Run `fm3d --endpoint https://host/mcp` to probe and change the endpoint without rotating the token.

Common issues:
- **Wrong path**: Must end in `/mcp` (not `/api/mcp`, `/mcp/`, etc.)
- **HTTP on non-loopback**: Use HTTPS for remote hosts
- **Trailing slash**: `https://host/mcp/` → remove trailing slash

## Authentication fails or returns HTTP 404

ForMesh3D's remote `/mcp` listener intentionally returns **HTTP 404** when:
- The Bearer token is missing, invalid, or rotated
- `FORMESH_MCP_ENABLED=false` on the server

Verify:
1. URL ends in `/mcp`
2. MCP is enabled in the ForMesh3D header card (generates token + sets `FORMESH_MCP_ENABLED=true`)
3. Run `fm3d --token` to enter and verify a replacement personal MCP bearer token

The wizard hides the token while typing. Use the **personal ForMesh3D MCP token**, not the server-internal `P3D_API_KEY`.

## The bridge exits before STDIO startup

Run `fm3d --setup` to verify the saved endpoint and token. A successful setup performs MCP initialization and remote `tools/list` discovery. Environment variables `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN`, when set, override saved values.

Debug by running manually:
```bash
FORMESH_MCP_LOG_LEVEL=DEBUG fm3d
```

Look for:
- `Remote MCP session initialized` → protocol handshake succeeded
- `Remote tool catalog loaded` → `tools/list` pagination complete
- Any error before these → connection/auth/schema issue

## Native compilation is skipped

Install GCC or Clang and rerun `fm3d --setup`. The standalone build is an optimization; the Python launcher remains usable if the native compiler is unavailable or Nuitka fails to build the current environment.

```bash
# Debian/Ubuntu
sudo apt-get install gcc

# macOS
xcode-select --install

# Then
fm3d --setup
```

Check `~/.local/share/formesh3d/native/fm3d` after setup — if present, the native binary was built and is being used.

## A remote tool call times out

The remote operation may already have been accepted. Check the ForMesh3D job/workspace before retrying. The bridge does not automatically replay uncertain tool calls.

**Do:**
```bash
# 1. Check workspace state
get_workspace(workspace_id)

# 2. Check job/operation/run status
get_job_status(job_id)
get_operation_status(operation_id)
get_workflow_run(run_id)

# 3. Only retry if state shows nothing was accepted
```

**Don't:**
- Immediately re-call the same tool
- Assume timeout = failure

## MCP client cannot find the command

Verify that the uv tool bin directory is on the MCP host's `PATH`, usually `~/.local/bin`. Use the absolute path to the compiled executable shown at the end of setup when the client has a restricted environment.

```bash
# Find the actual executable
which fm3d
# or
ls -la ~/.local/bin/fm3d
# or (if native built)
ls -la ~/.local/share/formesh3d/native/fm3d
```

Then use the absolute path in your MCP client config:
```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "/home/user/.local/share/formesh3d/native/fm3d"
    }
  }
}
```

## Tool not found in catalog

The bridge caches the remote `tools/list` for `FORMESH_MCP_TOOL_CACHE_TTL` seconds (default 30). If the remote server added/removed tools, either wait for the cache to expire or restart the bridge (restart your MCP client).

Force refresh by restarting the MCP client, or decrease the TTL:
```bash
FORMESH_MCP_TOOL_CACHE_TTL=5 fm3d
```

## Asset download does not save locally

Use the local `fm3d` bridge and call `download_asset` with the canonical `file_id` plus a local `destination_path` (absolute path or `file://` URI). The bridge accepts either the relative backend route or an absolute URL returned by the server, keeps only the validated `/api/v1/file-upload/download/<file_id>` path, and streams it from the configured MCP origin over HTTPS in 8 MiB chunks. The destination directory must already exist.

If the tool returns an invalid-route or HTTPS error, verify that `/api/v1/file-upload/download/` is routed through the same trusted HTTPS reverse proxy as `/mcp`. Direct remote MCP clients receive a relative backend route and must resolve it against that same origin; it is not a signed URL and has no per-download ticket or MCP bearer check. Keep the backend behind a trusted HTTPS reverse proxy.

## Agent registration did not update config

The registration helpers merge into existing JSON and keep a `.bak`. Check:
1. The config file exists and is valid JSON
2. You have write permission to the config directory
3. The `.bak` file contains the previous state (safe to restore)

Common locations:
- OpenCode: `~/.config/opencode/opencode.json`
- Claude Code: `~/.claude.json`
- Cursor: `~/.cursor/mcp.json`
- VS Code: `~/.vscode/mcp.json` (or workspace `.vscode/mcp.json`)

## "Remote MCP returned a tool that is not a typed protocol object"

The remote server returned a `tools/list` or `tools/call` response that the local MCP SDK cannot parse. This usually means a version mismatch between the bridge's MCP SDK (`mcp>=2.3.0,<3`) and the remote server's FastMCP version.

Fix: Update the bridge (`fm3d --update`) or align the remote server's FastMCP version.

## Verbose logging

```bash
# One-off
FORMESH_MCP_LOG_LEVEL=DEBUG fm3d

# Persistent (add to shell rc or deployment env)
export FORMESH_MCP_LOG_LEVEL=DEBUG
```

Logs go to STDERR; STDOUT is reserved for MCP protocol traffic.