# ForMesh3D MCP Bridge

![ForMesh3D MCP banner](assets/formesh3d-mcp-banner.png)

[![CI](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml)

**A local MCP bridge for your ForMesh3D server.** Run it from Cursor, Claude Code, VS Code, OpenCode, Windsurf, Gemini CLI, Antigravity, or another compatible MCP host.

The bridge exposes the tools provided by your configured ForMesh3D server through a local STDIO process. Tool execution, model loading, GPU scheduling, jobs, workspaces, and asset persistence remain on the remote ForMesh3D backend.

## What it does

- Discovers the remote MCP tool catalog at startup and forwards tool calls without duplicating backend logic.
- Uses Streamable HTTP to connect to the remote `/mcp` endpoint.
- Streams supported image and mesh uploads from a local file to the backend.
- Downloads generated assets directly to a local path and verifies their size and SHA-256 digest.
- Stores the endpoint and personal MCP token in per-user configuration, not in MCP client JSON.
- Provides CLI setup, status, agent registration, update, reinstall, and uninstall commands.

## How it works

```text
Cursor / Claude Code / VS Code / compatible MCP host
                       |
                  MCP over STDIO
                       |
                 fm3d (local)
                       |
          Streamable HTTP + Bearer token
                       |
              ForMesh3D remote /mcp
                       |
          Existing API, workers and storage
                       |
             Models, GPU, jobs, assets
```

The local process is a protocol bridge, not a second ForMesh3D server. It does not run models or GPU workloads.

## Requirements

- Linux, macOS, or Windows environment supported by Python and the installer.
- Python 3.11 or newer for development and source installation.
- A reachable ForMesh3D server with its MCP endpoint enabled.
- A personal MCP bearer token issued by that ForMesh3D server.
- `uv` is installed by the public installer if it is not already available.

No GitHub token, GitHub login, CUDA toolkit, PyTorch installation, model weights, or local GPU is required to install or run the bridge. A personal ForMesh3D MCP token is required to authenticate with your remote server.

## Install

The repository is public. Install the latest source with:

```bash
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash
```

The installer installs or updates the bridge and prints the next step. It does not automatically start the setup wizard.

After installation, configure your ForMesh3D endpoint:

```bash
fm3d --setup
```

The setup wizard asks for the remote MCP URL and personal bearer token, validates the connection, and saves the settings locally. The endpoint normally has the form:

```text
https://your-server.example.com/mcp
```

For local development, a loopback URL such as `http://127.0.0.1:7842/mcp` is also accepted.

## First connection

The quickest path is:

```bash
# Install the bridge
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# Configure the remote server
fm3d --setup

# Check the saved configuration
fm3d --status

# Start the local MCP server
fm3d
```

Add `fm3d` as a local STDIO server in your MCP client. Some clients can be registered automatically:

```bash
fm3d --agent cursor
fm3d --agent claude
fm3d --agent opencode
```

See [MCP client examples](examples/EXAMPLES.md) for configuration snippets and [configuration](docs/CONFIGURATION.md) for endpoint and credential details.

## CLI reference

| Command | Description |
|---|---|
| `fm3d --help` | Display CLI help |
| `fm3d --version` | Display the installed version |
| `fm3d --setup` | Run first-time setup or reconfigure the connection |
| `fm3d --setup --endpoint URL --agent NAME` | Configure an endpoint and register an agent |
| `fm3d --setup --endpoint URL --token TOKEN --agent NAME` | Configure non-interactively |
| `fm3d --endpoint URL --token TOKEN` | Update endpoint and token |
| `fm3d --status` | Display configuration status |
| `fm3d --agent NAME` | Register the bridge in an MCP client |
| `fm3d --update` | Fetch the latest source and rebuild |
| `fm3d --reinstall` | Force a rebuild from the current source checkout |
| `fm3d --uninstall` | Remove the bridge and its local settings |

`formesh3d` is an alias for `fm3d`. Running either command without a management option starts the STDIO MCP server.

The installer also supports these shell modes:

```bash
bash install.sh            # install or update
bash install.sh update     # update an existing installation
bash install.sh reinstall  # force a clean rebuild
bash install.sh rm         # uninstall and remove local settings
```

## Supported MCP clients

Agent registration is available for:

| Agent | Registration name |
|---|---|
| OpenCode | `opencode` |
| Claude Code | `claude` |
| Claude Desktop | `claude-desktop` |
| Cursor | `cursor` |
| Antigravity | `antigravity` |
| Windsurf | `windsurf` |
| Gemini CLI | `gemini` |

The registration helper merges the bridge entry into the existing client configuration, creates a backup, and applies owner-only permissions where supported. The bearer token is not copied into client configuration.

MCP client configuration formats can change. Check your client's current documentation when registering the bridge manually.

## Uploads

The local `upload` tool accepts a local absolute path or a `file://` URI. The MCP host must provide a path that the bridge process can read.

For servers that expose the metadata-based upload contract, the bridge requests a short-lived upload ticket and streams the file to the backend over HTTPS in 8 MiB chunks. The ticket is single-use and expires after five minutes.

For the current ForMesh3D `upload(file_path)` contract, loopback endpoints may receive the local path directly; remote endpoints receive the file through the MCP server's authenticated transfer route so a local path is never sent to another host.

Current backend limits documented by this bridge are 50 MiB for images and 200 MiB for meshes. The reverse proxy must allow the corresponding request body size and route `/api/v1/file-upload/direct/` for metadata-ticket uploads, or the MCP transfer route `/upload` for the current streamed contract, on the same public origin as `/mcp`.

Supported image formats: PNG, JPEG, WebP, BMP, TIFF, and TGA.

Supported mesh formats: GLB, OBJ, FBX, PLY, STL, GLTF, and USDZ.

The deprecated `upload_image` tool name remains supported as an alias.

Set `FORMESH_MCP_UPLOAD_TIMEOUT` to adjust the direct upload request timeout. The default is 1800 seconds and the maximum is 7200 seconds.

## Downloads

The local bridge adapts `download_asset` to accept a `file_id` and local `destination_path`. The destination can be an absolute path or a `file://` URI, and its parent directory must already exist.

The bridge validates the backend download route and streams the response from the configured MCP origin in 8 MiB chunks. It verifies the exact byte count and SHA-256 digest returned by the backend, checks Content-Length when provided, and enforces a 2 GiB maximum. The completed file is published atomically and an existing destination is never overwritten. Incomplete temporary files are removed after failure.

File contents do not pass through MCP JSON or Base64. The download proxy route requires the personal MCP Bearer token; the bridge sends that token when streaming from the configured MCP origin, and the remote server keeps its backend credential server-side. Keep the endpoint behind a trusted HTTPS reverse proxy. The bridge forwards the live catalog dynamically, so LOD, collision, texture bake, and game engine export tools appear automatically when advertised by the remote server; `export_engine_package` and `get_baked_map_route` return authenticated relative routes that a client can fetch with the same personal token to stream generated files without placing bytes in MCP JSON.

## Security and reliability

- HTTPS is required for remote endpoints. Plain HTTP is allowed only for loopback development.
- The personal bearer token is stored locally and is not written to MCP client JSON, shell history, or logs.
- Environment variables can override saved settings for managed deployments.
- STDOUT is reserved for MCP protocol messages. Diagnostics are written to STDERR.
- Remote calls are not replayed automatically after an ambiguous timeout or disconnect. Check the ForMesh3D job or workspace before retrying a state-changing operation.
- Concurrent calls and payload sizes are bounded.
- The bridge does not run a local API server, database, scheduler, model, or GPU worker.

Read the [security policy](SECURITY.md) before deploying the bridge in a shared or production environment.

## Documentation

| Document | Contents |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | Components, request flow, boundaries, and execution semantics |
| [Configuration](docs/CONFIGURATION.md) | Setup, environment variables, credentials, and reverse proxy requirements |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common installation, connection, upload, and download issues |
| [Examples](examples/EXAMPLES.md) | MCP client configuration examples |
| [Contributing](CONTRIBUTING.md) | Development workflow and contribution guidelines |
| [Security](SECURITY.md) | Vulnerability reporting and security boundaries |
| [Changelog](CHANGELOG.md) | Version history |

## Development

Clone the repository, then install the development dependencies:

```bash
uv sync --all-groups --locked
```

Run the same checks used by the project workflow:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## Release status

**Current documentation release: v1.0.0.**

The package version is `1.0.0`. This repository provides the public source and installer. A PyPI distribution is not currently published, so install from the GitHub source using the command above.

## License

MIT. See [LICENSE](LICENSE).
