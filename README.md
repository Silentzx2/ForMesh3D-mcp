# ForMesh3D MCP

![ForMesh3D MCP banner](assets/formesh3d-mcp-banner.png)

[![CI](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/Silentzx2/ForMesh3D-mcp/actions/workflows/ci.yml)

> **Development in progress — not ready for general use.** This package is actively being built and may change without notice. If you'd like to help, open an issue or send a pull request (see [CONTRIBUTING.md](CONTRIBUTING.md)). Do not depend on it in production yet.

A fast local **STDIO MCP bridge** for your ForMesh3D server. It exposes the remote server's live tools to Cursor, Claude Code, VS Code and other MCP clients without copying backend logic, models, scheduler code or GPU workloads onto the user's machine.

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

The bridge discovers the live remote tool catalog. Tool names, arguments, schemas and results are forwarded from the ForMesh3D server; this project does not maintain a second tool catalog.

## Install

The one-line installer is intended for the public release:

```bash
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash
```

**Repository visibility:** the GitHub repository is currently private. This unauthenticated command will work after the repository is made public. No GitHub token or login prompt is built into the installer. Until then, install from an authenticated local checkout:

```bash
git clone https://github.com/Silentzx2/ForMesh3D-mcp.git
cd ForMesh3D-mcp
uv tool install --python 3.11 --with 'Nuitka>=4.4,<5' .
fm3d --setup
```

The installer installs `uv`, installs the bridge and Nuitka, then starts the animated setup wizard. It does not install CUDA, PyTorch, model weights, or any ForMesh3D backend components.

## Setup and CLI

The public CLI has five management options: `--help`, `--version`, `--setup`, `--endpoint URL`, and `--token`.

| Command | Purpose |
|---|---|
| `fm3d --help` | Show CLI help |
| `fm3d --version` | Show installed version |
| `fm3d --setup` | First-time setup or full reconfiguration wizard |
| `fm3d --endpoint https://host/mcp` | Validate and change the remote endpoint |
| `fm3d --token` | Rotate the personal MCP token using hidden terminal input |

`formesh3d` is the long command alias for `fm3d`. With no management option, the CLI starts the local MCP server over STDIO:

```bash
fm3d
# or
formesh3d
```

Setup asks for the full Streamable HTTP endpoint (normally ending in `/mcp`) and the personal ForMesh3D MCP token. It validates the remote MCP handshake and reads the tool catalog before saving anything.

### Credential storage

- Endpoint URL: stored in the per-user `config.json` with owner-only file permissions.
- Personal MCP bearer token: stored in the operating system credential store, not in a config file.
- Supported secure stores: macOS Keychain, Windows Credential Manager, and Linux Secret Service/GNOME Keyring or KWallet.
- There is no plaintext fallback. On Linux, unlock or configure a Secret Service/KWallet provider before running setup.
- The package never requests or stores the backend-internal `P3D_API_KEY`.

The optional runtime environment variables `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` override the stored endpoint and token for advanced deployments. Optional tuning variables are documented in [configuration](docs/configuration.md).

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

## Runtime behavior and safety

- One reusable remote MCP session and HTTP connection pool per local process.
- Dynamic `tools/list` discovery, remote pagination and a bounded in-memory catalog cache.
- Remote tool schemas, metadata and structured result content are forwarded without a hand-maintained duplicate catalog.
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

See [architecture](docs/architecture.md), [configuration and security](docs/configuration.md), [development](docs/development.md), and [troubleshooting](docs/troubleshooting.md). The original implementation plan is retained in [TASKS.md](docs/TASKS.md), with later implementation decisions appended separately.

## Distribution status

No PyPI release is published yet. Before publishing, verify distribution-name ownership, create a protected release tag, and configure PyPI Trusted Publishing. Keep this GitHub repository private until the stable public release is ready.

## License

MIT. See [LICENSE](LICENSE).
