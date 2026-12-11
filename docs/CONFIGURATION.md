# Configuration and Security

## First-time setup

Run `fm3d --setup`. The wizard validates the remote MCP endpoint, verifies the personal bearer token by initializing an MCP session and listing tools, then stores both in the per-user `.env` file.

- **Endpoint and token**: `~/.config/formesh3d/.env`, written atomically with owner-only permissions (`0600` on POSIX).
- Process environment variables override the values in `.env`.
- Older OS-keyring and token-file credentials remain a fallback for existing installations.
- The token is never written to project files, shell history, MCP client JSON, or logs.

### Legacy credential fallback: Python Keyring

| Platform | Secure store |
|---|---|
| macOS | Keychain |
| Windows | Credential Manager |
| Linux | Secret Service (GNOME Keyring) or KWallet |

These stores are read only as a compatibility fallback for installations created by older bridge versions. New setup stores the endpoint and token in `.env`; the runtime checks the process environment, then `.env`, then the legacy keyring/token file.

## Change settings

```bash
fm3d --setup                    # Full reconfiguration wizard
fm3d --endpoint https://your-server.example/mcp
fm3d --token                    # Rotate token (prompts for new value)
```

`--setup` is also the reconfiguration option. `--endpoint` probes the new endpoint using the current key before saving it. `--token` verifies the new key against the saved endpoint before updating the token in `.env`.

### Agent registration

```bash
fm3d --agent opencode           # Register in ~/.config/opencode/opencode.json
fm3d --agent claude             # Register in ~/.claude.json
fm3d --agent cursor             # Register in ~/.cursor/mcp.json
# etc.
```

Agents can also be registered non-interactively during setup:
```bash
fm3d --setup --endpoint https://host/mcp --agent opencode
fm3d --setup --endpoint https://host/mcp --token <TOKEN> --agent claude
```

## Environment overrides

Environment variables override values in the per-user `.env` file. The bridge reads the process environment first, then the per-user `.env` file. It does not read the legacy `config.json` file for endpoint configuration.

| Name | Default | Constraints |
|---|---:|---|
| `FORMESH_MCP_URL` | saved endpoint | Absolute HTTP(S) URL with MCP path (normally `/mcp`); no credentials, query or fragment. |
| `FORMESH_MCP_TOKEN` | saved `.env` token or legacy credential fallback | Personal token, at least 32 characters with no whitespace or control characters. |
| `FORMESH_MCP_CONNECT_TIMEOUT` | `30` seconds | `(0, 300]` |
| `FORMESH_MCP_READ_TIMEOUT` | `300` seconds | `(0, 3600]` |
| `FORMESH_MCP_UPLOAD_TIMEOUT` | `1800` seconds | `(0, 7200]`; direct HTTPS file-transfer read/write timeout, including backend validation response time. |
| `FORMESH_MCP_TOOL_CACHE_TTL` | `30` seconds | `(0, 3600]` |
| `FORMESH_MCP_MAX_CONCURRENT_CALLS` | `8` | `1..128` |
| `FORMESH_MCP_MAX_ARGUMENT_BYTES` | `4194304` (4 MiB) | `1..67108864`; upload/download arguments contain local paths and IDs/metadata, never file bytes. |
| `FORMESH_MCP_MAX_RESULT_BYTES` | `33554432` (32 MiB) | `1..134217728` (keeps headroom for the 5 MiB Base64 thumbnail result) |
| `FORMESH_MCP_MAX_SSE_EVENT_SIZE` | `FORMESH_MCP_MAX_RESULT_BYTES` (32 MiB) | `1..134217728` (overrides MCP SDK's 1 MiB SSE event cap for Base64 thumbnails) |
| `FORMESH_MCP_LOG_LEVEL` | `WARNING` | `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG` |

HTTPS is required for non-loopback endpoints. Plain HTTP is accepted only for localhost or loopback IP addresses during local development. The token is sent only in the HTTP `Authorization: Bearer` header, and HTTP redirects are restricted to same-origin via the MCP SDK (`follow_redirects=False` on `httpx2.AsyncClient`). Never use the backend-internal `P3D_API_KEY` here.

## Direct file uploads

The bridge accepts an absolute local path or a `file://` URI. An attachment is supported when the MCP host exposes it as a readable local file. When the server exposes the metadata-based upload contract, the bridge sends only filename, file type, byte count and optional workspace ID through MCP, then streams file bytes directly over HTTPS using a short-lived, single-use backend ticket. When the server only exposes `upload(file_path)`, the bridge forwards the resolved local path only for a loopback MCP endpoint (same filesystem). A remote endpoint is refused so the local path is never leaked; such a server must expose a streamed upload route. The backend enforces 50 MiB image and 200 MiB mesh limits.

## Asset downloads

Downloads use the existing backend route. The bridge accepts a relative route or an absolute URL from the server, keeps only the exact `/api/v1/file-upload/download/<file_id>` path, and fetches it from the configured MCP origin. It requires and verifies the declared byte count and SHA-256, plus Content-Length when present. Missing or invalid integrity metadata rejects the download. It refuses to overwrite an existing local destination and removes incomplete temporary files. The bridge enforces a 2 GiB maximum streamed download. The download endpoint itself does not require the MCP bearer token; the bridge deliberately does not forward that token to this route.

## Local file permissions

The configuration directory is created with owner-only permissions where supported. The `.env` file is written atomically with mode `0600` on POSIX systems and contains the endpoint and token. Legacy keyring and token-file credentials are read only as fallbacks; new setup does not write them.

Agent registration helpers write MCP client config files with owner-only permissions and keep a `.bak` of the original.

## Installer

The repository is public. The root `install.sh` clones the repository with `git` into `~/.local/share/formesh3d/source` (or installs the local checkout it is run from) and is intended to work without a GitHub login. It does not implement a GitHub login flow or ask for a GitHub token. Re-running it fetches the latest commit with `git`; when run from a local checkout, it installs that tree as-is.

Modes: `install` (default), `update`, `reinstall`, and `rm`. The `rm` mode removes the executables, the source checkout, saved settings, and the stored token. The same lifecycle is available from the installed CLI:

```bash
fm3d --update       # git fetch + rebuild from ~/.local/share/formesh3d/source
fm3d --reinstall    # rebuild from the current source tree
fm3d --uninstall    # remove fm3d, settings, source checkout and token
```

## Operational notes

An MCP client cancellation does not necessarily cancel a remote GPU job. Use the ForMesh3D job/workspace controls to inspect or cancel backend work. Do not automatically retry a tool call after a timeout or disconnect when the remote operation may already have started.

### Credential file locations (per user)

| File | Purpose | Permissions |
|---|---|---|
| `~/.config/formesh3d/.env` | Primary endpoint + token store | `0600` |
| `~/.config/formesh3d/token` | Legacy token fallback | `0600` |
| OS keyring | Legacy token fallback | OS-managed |

### Verifying setup

```bash
fm3d --status
# Output:
# {
#   "configured": true,
#   "endpoint": "https://your-host/mcp",
#   "token_source": "env_file",
#   "env_file": "/home/user/.config/formesh3d/.env",
#   "version": "1.0.0"
# }
```

`token_source` values: `env`, `env_file`, `legacy_store`, `none`.