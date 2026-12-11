# ForMesh3D MCP Bridge

![ForMesh3D MCP banner](assets/formesh3d-mcp-banner.png)

[![CI](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml)

A fast local **STDIO MCP bridge** for your ForMesh3D server. It exposes the remote server's live tools to Cursor, Claude Code, VS Code and other MCP clients. File uploads and downloads stream directly between the local client and backend over HTTPS when the server exposes streamed routes; backend models, scheduler code and GPU workloads remain remote.

## How it works

```text
Cursor / Claude Code / VS Code / any MCP host
                    │ MCP over STDIO
                    ▼
             fm3d (local process)
              │ tools/list + tools/call
              │ HTTPS + Bearer token
              ▼
          ForMesh3D remote /mcp
              │ existing API and workers
              ▼
       Models · GPU · Jobs · Workspaces
```

The bridge discovers the live remote tool catalog at startup and forwards remote operations without duplicating backend logic. Upload and download have local adapters: MCP clients provide local file paths, while file bytes move directly over HTTPS rather than through MCP.

## Install

The one-line installer is intended for the public release:

```bash
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash
```

**Repository visibility:** this GitHub repository is public. The unauthenticated installer above can clone it without a GitHub login; no GitHub token is required. Installation and first-time connection setup are separate steps: after installation, run `fm3d --setup` or use the documented non-interactive `--setup` arguments.

The installer installs `uv`, then installs the bridge and Nuitka, and prints the next-step command. It does not automatically start the setup wizard. Run `fm3d --setup` after installation to configure the remote endpoint and token. It does not install CUDA, PyTorch, model weights, or any ForMesh3D backend components. Re-run it to update:

```bash
bash install.sh            # install (or update) and run setup
bash install.sh update     # update an existing install
bash install.sh reinstall  # force a clean rebuild
bash install.sh rm         # remove everything, including settings and token
```

## Setup and CLI

The public CLI has management options: `--help`, `--version`, `--setup`, `--endpoint URL`, `--token [TOKEN]`, `--agent NAME`, `--status`, `--update`, `--reinstall`, and `--uninstall`.

| Command | Purpose |
|---|---|
| `fm3d --help` | Show CLI help |
| `fm3d --version` | Show installed version |
| `fm3d --setup` | First-time setup or full reconfiguration wizard |
| `fm3d --setup --endpoint URL --agent NAME` | Non-interactive setup + register agent |
| `fm3d --setup --endpoint URL --token TOKEN --agent NAME` | Fully non-interactive setup |
| `fm3d --endpoint URL --token TOKEN` | Update endpoint + token |
| `fm3d --status` | JSON status (configured, endpoint, token_source, version) |
| `fm3d --agent NAME` | Register bridge in MCP client config |
| `fm3d --update` | Fetch the latest source from git and rebuild |
| `fm3d --reinstall` | Rebuild from the current source tree |
| `fm3d --uninstall` | Remove fm3d, saved settings, source checkout and token |

`formesh3d` is the long command alias for `fm3d`. With no management option, the CLI starts the local MCP server over STDIO:

```bash
fm3d
# or
formesh3d
```

### Agent-First Setup (AI Agents)

ForMesh3D MCP is designed for AI agents (OpenCode, Claude Code, Cursor, Antigravity, Windsurf, Gemini CLI, Claude Desktop) to configure it without human interaction:

```bash
# 1. Install (one-line)
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# 2. Configure + register agent (example: opencode)
fm3d --setup --endpoint https://your-host/mcp --agent opencode

# 3. If token_source is "none", the agent tells the human:
#    "Add FORMESH_MCP_TOKEN=<token> to ~/.config/formesh3d/.env and restart your MCP client"

# 4. Restart the MCP client, then verify
fm3d --status
```

The installer prints a full command cheat sheet after installation so agents can immediately pick the right flags.

### Supported Agents

| Agent | Config File | Config Style |
|---|---|---|
| `opencode` | `~/.config/opencode/opencode.json` | `mcp.formesh3d` |
| `claude` (Claude Code) | `~/.claude.json` | `mcpServers.formesh3d` |
| `claude-desktop` | Platform-specific | `mcpServers.formesh3d` |
| `cursor` | `~/.cursor/mcp.json` | `mcpServers.formesh3d` |
| `antigravity` | `~/.gemini/config/mcp_config.json` | `mcpServers.formesh3d` |
| `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `mcpServers.formesh3d` |
| `gemini` | `~/.gemini/settings.json` | `mcpServers.formesh3d` |

All writers merge into existing JSON, keep a `.bak`, and write with owner-only permissions. **The token is never written to the client config** — `fm3d` reads it from the environment or `.env` file.

### Credential Storage Resolution Order

1. Process environment: `FORMESH_MCP_URL`, `FORMESH_MCP_TOKEN`
2. `~/.config/formesh3d/.env` (primary persistent store; owner-only, mode `0600`)
3. Legacy OS keyring / `~/.config/formesh3d/token` fallback for installations created by older bridge versions

**Never ask the user for the token in chat.** The human pastes it into `<config dir>/.env`:

```bash
echo "FORMESH_MCP_TOKEN=<your-personal-token>" >> ~/.config/formesh3d/.env
chmod 600 ~/.config/formesh3d/.env
```

### Credential storage

- The endpoint URL and personal MCP bearer token are stored together in `~/.config/formesh3d/.env`, with owner-only directory/file permissions (`0700`/`0600` on POSIX).
- Process environment variables override values in `.env`.
- Older keyring and token-file credentials remain a fallback for existing installations; new setup writes the `.env` file.
- The package never requests or stores the backend-internal `P3D_API_KEY`.

The optional runtime environment variables `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` override the stored endpoint and token for advanced deployments. Optional tuning variables are documented in [configuration](docs/CONFIGURATION.md).

## Native CLI build

During setup, the CLI attempts a same-machine Nuitka standalone build and installs `fm3d`/`formesh3d` launchers that point to the compiled executable. A C compiler (GCC or Clang) is required. If compilation is unavailable or fails, the normal Python launcher stays installed and the bridge remains usable.

The compiled executable reduces Python launcher/import overhead; remote MCP calls still depend on network latency and the ForMesh3D server. No remote-operation speedup is claimed without an end-to-end benchmark.

## MCP client configuration

Use the `fm3d` command as a local STDIO MCP server. Setup stores the credentials securely on the same user account, so client configuration does not contain the bearer token.

### Cursor

Add to `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d"
    }
  }
}
```

### Claude Code

```bash
claude mcp add --transport stdio --scope user formesh3d -- fm3d
```

### VS Code / GitHub Copilot

Add to the supported MCP configuration file:

```json
{
  "servers": {
    "formesh3d": {
      "type": "stdio",
      "command": "fm3d",
      "args": []
    }
  }
}
```

MCP client configuration formats can change. Confirm the current format in the [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) or the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

## Image and mesh uploads

The canonical `upload` tool accepts a local absolute file path or a `file://` URI. This supports ordinary filesystem files and attachments that the MCP host has materialized as local files. The host must provide a readable path/URI; raw file bytes are never placed in MCP tool arguments.

The local bridge requests a short-lived, single-use upload ticket from servers that expose the metadata-based `upload` contract. It then streams the file directly to the backend using HTTPS `PUT` in 8 MiB chunks. The ticket is scoped to the declared file metadata and expires after five minutes. The bridge does not automatically retry an upload after a network failure because the backend may already have committed it.

Servers that expose the newer `upload(file_path)` contract are also supported: the bridge forwards the local path only when the configured MCP endpoint is loopback, meaning the server shares this filesystem. For a remote endpoint the bridge refuses instead of leaking the local path, so the backend must expose the streamed upload route to accept files.

The backend enforces its existing limits: 50 MiB for images and 200 MiB for meshes. Oversized files are rejected with a compression/reduction instruction. The HTTPS reverse proxy must route `/api/v1/file-upload/direct/` to FastAPI on the same public origin as `/mcp`, allow request bodies up to at least 200 MiB, and use an upload timeout long enough for the transfer. For Nginx, configure `client_max_body_size 200m` and consider `proxy_request_buffering off` on this API location to avoid proxy-side full-body buffering. Supported image formats: PNG, JPEG, WebP, BMP, TIFF and TGA. Supported mesh formats: GLB, OBJ, FBX, PLY, STL, GLTF and USDZ. The deprecated `upload_image` name remains as an alias.

Set `FORMESH_MCP_UPLOAD_TIMEOUT` to adjust the direct upload request read/write timeout, including backend validation response time (default 1800 seconds; maximum 7200 seconds).
## Asset downloads

The local bridge adapts `download_asset` to accept `file_id` and `destination_path` (a local path or `file://` URI). It accepts either a relative backend route or an absolute URL from the server, keeps only the exact `/api/v1/file-upload/download/<file_id>` path, then streams the file over same-origin HTTPS in 8 MiB chunks to a temporary file beside the destination. The bridge requires exact metadata byte count and SHA-256, verifies Content-Length when present and actual streamed bytes, and enforces a 2 GiB maximum download size. Missing or invalid integrity metadata rejects the download. It publishes the completed file atomically without replacing an existing destination; if the destination already exists, choose another path. Partial files are removed on failure.

File bytes never pass through MCP JSON or Base64. The backend route is the existing relative download route, not a signed URL, and it has no per-download ticket or MCP bearer check. Keep the backend behind the same trusted HTTPS reverse proxy and treat `file_id` as access-bearing.


## Runtime behavior and safety

- One reusable remote MCP session and HTTP connection pool per local process.
- Dynamic `tools/list` discovery, remote pagination and a bounded in-memory catalog cache.
- Remote tool schemas, metadata and structured result content are forwarded without a hand-maintained duplicate catalog, except upload and download inputs are adapted locally to filesystem paths.
- Concurrent calls are bounded; payload limits are enforced locally.
- No automatic replay of a tool call after an ambiguous timeout or disconnect. Check the ForMesh3D job/workspace before retrying a call whose outcome may be unknown.
- HTTPS is required for non-loopback endpoints. Plain HTTP is accepted only for local development.
- STDOUT is reserved for MCP protocol traffic during bridge operation; diagnostics go to STDERR.
- No local HTTP server, database, scheduler, model weights, CUDA or PyTorch.

## Development

```bash
uv sync --all-groups
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

See [architecture](docs/ARCHITECTURE.md), [configuration and security](docs/CONFIGURATION.md), and [troubleshooting](docs/TROUBLESHOOTING.md).

## Distribution status

No PyPI release is published yet. The GitHub source repository is public; before publishing to PyPI, verify distribution-name ownership, create a protected release tag, and configure PyPI Trusted Publishing.

## License

MIT. See [LICENSE](LICENSE).