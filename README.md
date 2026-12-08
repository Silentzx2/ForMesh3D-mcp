# ForMesh3D MCP Bridge

[![CI](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml)

A small local **STDIO MCP server** that exposes the tools from your existing ForMesh3D remote MCP server. It is a transport bridge, not another 3D backend: models, GPU execution, workspace state and tool business logic remain on your ForMesh3D server.

## Architecture

```text
Cursor / Claude Code / VS Code / another MCP host
                  │ MCP over STDIO
                  ▼
       formesh3d-mcp (local Python process)
          │ dynamic tools/list + tools/call
          │ Authorization: Bearer <personal token>
          ▼
       ForMesh3D remote MCP /mcp
          │ existing FastAPI, scheduler and workers
          ▼
       Models · GPU · Jobs · Workspaces · Assets
```

The bridge discovers the remote tool catalog at runtime. It does not duplicate tool names, schemas or business logic. Remote tools added or removed on the ForMesh3D server appear after the local catalog cache expires (30 seconds by default) or the local client refreshes its tool list.

## Install

Requirements: Linux or macOS, `curl`, and a ForMesh3D personal MCP bearer token. The installer installs `uv` when missing, downloads this repository at the selected Git ref and installs the CLI using `uv tool install`. It does not install CUDA, PyTorch or model weights.

### Current repository visibility

This GitHub repository is currently **private**. An unauthenticated `raw.githubusercontent.com` curl command will therefore not work unless the repository is made public. Do not make the repository public just to use the installer; that is a separate visibility decision.

For a private repository, use a GitHub token with read access to this repository. The following fetches the installer using the authenticated GitHub Contents API; the token is passed through curl's stdin config rather than a command-line argument. The installer then uses the token to fetch the source archive. Use `main` for the repository default branch. `FORMESH3D_MCP_REF` can instead target another branch or a tag such as `refs/tags/v0.1.0`.

```bash
export GH_TOKEN="$(gh auth token)"
export FORMESH3D_MCP_REF="main"
set -o pipefail
printf 'header = "Authorization: Bearer %s"\nheader = "Accept: application/vnd.github.raw"\n' "$GH_TOKEN" \
  | curl --config - --fail --silent --show-error --location \
      "https://api.github.com/repos/Silentzx2/ForMesh3D-mcp/contents/scripts/install.sh?ref=${FORMESH3D_MCP_REF}" \
  | bash
unset GH_TOKEN
```

`gh auth token` requires the GitHub CLI to be authenticated and the token to have repository Contents: read permission. Alternatively, export `GH_TOKEN` from your approved secret manager. Never paste the token into a shared config or commit it.

After the repository is public, the no-auth installer command is:

```bash
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/scripts/install.sh | bash
```

The raw installer source is available at [`scripts/install.sh`](scripts/install.sh). Override `FORMESH3D_MCP_REF` to install another branch (for example `dev`) or a full tag ref (for example `refs/tags/v0.1.0`). After installation, `formesh3d-mcp` is available as a local CLI command.

### Manual install / development

```bash
git clone https://github.com/Silentzx2/ForMesh3D-mcp.git
cd ForMesh3D-mcp
uv sync --locked
uv tool install --force --python 3.11 .
```

## Configure

The bridge reads configuration only from environment variables supplied by the MCP host. It does not search for `.env` files and does not persist the token.

| Variable | Required | Default | Purpose |
|---|---:|---:|---|
| `FORMESH_MCP_URL` | Yes | — | Full remote Streamable HTTP endpoint, usually `https://your-host/mcp`. |
| `FORMESH_MCP_TOKEN` | Yes | — | Personal ForMesh3D MCP bearer token (minimum 32 characters). |
| `FORMESH_MCP_CONNECT_TIMEOUT` | No | `30` | Connect, write and pool timeout in seconds. |
| `FORMESH_MCP_READ_TIMEOUT` | No | `300` | Remote response/read timeout in seconds. |
| `FORMESH_MCP_TOOL_CACHE_TTL` | No | `30` | Remote catalog cache lifetime in seconds. |
| `FORMESH_MCP_MAX_CONCURRENT_CALLS` | No | `8` | Maximum simultaneous remote tool calls. |
| `FORMESH_MCP_MAX_ARGUMENT_BYTES` | No | `4194304` | Local JSON argument size limit. |
| `FORMESH_MCP_MAX_RESULT_BYTES` | No | `20971520` | Local JSON result size limit. |
| `FORMESH_MCP_LOG_LEVEL` | No | `WARNING` | `CRITICAL`, `ERROR`, `WARNING`, `INFO` or `DEBUG`. Logs go to stderr. |

HTTPS is required for non-loopback endpoints. Plain HTTP is accepted only for `localhost` or a loopback IP during local development. The token is sent only in the HTTP `Authorization` header. Never use the internal ForMesh3D `P3D_API_KEY` here; it belongs to the backend and is not accepted by this package.

## MCP host setup

Use the installed `formesh3d-mcp` executable as the local command. All client examples below use placeholder values; insert your endpoint and token into a local, uncommitted configuration file or have your host inject them from its environment.

### Cursor

Add this server to `~/.cursor/mcp.json` (all projects) or `.cursor/mcp.json` (current project):

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "formesh3d-mcp",
      "env": {
        "FORMESH_MCP_URL": "https://YOUR_FORMESH3D_HOST/mcp",
        "FORMESH_MCP_TOKEN": "YOUR_PERSONAL_MCP_TOKEN"
      }
    }
  }
}
```

### Claude Code

Claude Code can register the command as a local STDIO server. Provide the two environment variables through its supported MCP environment configuration and keep credentials out of project-shared files:

```bash
claude mcp add --transport stdio --scope user formesh3d -- formesh3d-mcp
```

Then configure `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` in the user-level environment used by Claude Code before it launches MCP processes. See the [Claude Code MCP documentation](https://code.claude.com/docs/en/mcp) for current configuration and process-environment behavior.

### VS Code / GitHub Copilot

For the native Copilot harness, use `~/.copilot/mcp-config.json` (or `$COPILOT_HOME/mcp-config.json`) or a workspace-root `.mcp.json`:

```json
{
  "mcpServers": {
    "formesh3d": {
      "type": "stdio",
      "command": "formesh3d-mcp",
      "args": [],
      "env": {
        "FORMESH_MCP_URL": "${FORMESH_MCP_URL}",
        "FORMESH_MCP_TOKEN": "${FORMESH_MCP_TOKEN}"
      },
      "tools": ["*"]
    }
  }
}
```

Provide those variables in the environment of the host running the MCP process. Do not use the deprecated editor-managed `servers` format for a new Copilot configuration. See the [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

### Generic STDIO host

A compatible MCP host needs to launch `formesh3d-mcp` as a child process and provide the two required environment variables. STDOUT is reserved for MCP protocol frames; diagnostics are written to STDERR.

## Runtime behavior and safety

- One reusable remote `mcp.Client` session and HTTP connection pool per local process.
- Dynamic `tools/list` discovery, remote pagination, a bounded in-memory cache and local pagination.
- Tool fields are forwarded only if the local SDK can represent them. Unsupported schema/result fields fail visibly rather than being silently discarded.
- The SDK negotiates the remote protocol. Older 2025-era tool results that omit `resultType` are normalized to `complete` for the current SDK.
- Tool result blocks and structured content are forwarded as protocol objects, not flattened into a text string.
- Concurrent calls are bounded. Payload limits are enforced locally.
- The bridge never automatically replays a tool call after an ambiguous failure. Check the ForMesh3D job/workspace before retrying a call whose outcome may be unknown.
- No local database, web server, model weights, CUDA, PyTorch, scheduler or workspace-file access.
- The bridge does not implement tools, resources or prompts that the remote service does not expose.

## CLI

```bash
formesh3d-mcp --version
formesh3d-mcp --help
```

The process runs until the MCP host closes STDIO or sends a shutdown signal. There is no local HTTP listener.

## Development

```bash
uv sync --locked
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

See [architecture](docs/architecture.md), [configuration/security](docs/configuration.md), [development](docs/development.md) and [troubleshooting](docs/troubleshooting.md). The full implementation plan is retained verbatim in [`docs/TASKS.md`](docs/TASKS.md).

## Distribution status

This repository contains the source package and GitHub Actions CI. A PyPI release / `uvx --from formesh3d-mcp formesh3d-mcp` command is **not published yet**. Verify distribution-name availability and configure trusted publishing before creating a public PyPI release. Until then, use the installer or install from a Git checkout.

## License

MIT. See [`LICENSE`](LICENSE).