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

The installer installs `uv`, then installs the bridge and Nuitka, and finally starts the setup wizard. It does not install CUDA, PyTorch, model weights, or any ForMesh3D backend components. Re-run it to update:

```bash
bash install.sh            # install (or update) and run setup
bash install.sh update     # update an existing install
bash install.sh reinstall  # force a clean rebuild
bash install.sh rm         # remove everything, including settings and token
```

## Setup and CLI

The public CLI has management options: `--help`, `--version`, `--setup`, `--endpoint URL`, `--token [TOKEN]`, `--agent NAME`, `--status`, `--update`, `--reinstall`, `--uninstall`, `--install-skills`.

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
| `fm3d --install-skills --agent NAME` | Install skills & slash commands |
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
2. Config file: `~/.config/formesh3d/.env` (owner-only, human-edited)
3. OS keyring / `~/.config/formesh3d/token` (written by wizard)

**Never ask the user for the token in chat.** The human pastes it into `<config dir>/.env`:
```bash
echo "FORMESH_MCP_TOKEN=<your-personal-token>" >> ~/.config/formesh3d/.env
chmod 600 ~/.config/formesh3d/.env
```

### Skills & Slash Commands

Run `fm3d --install-skills --agent NAME` to copy skills and slash commands into the agent's global directories. The repository includes:

- `skills/formesh3d/SKILL.md` — agent-facing usage guide
- `skills/formesh3d/commands/status.md` — `formesh3d-status` slash command
- `skills/formesh3d/commands/setup.md` — `formesh3d-setup` slash command
- `skills/formesh3d/commands/rotate-token.md` — `formesh3d-rotate-token` slash command

### Credential storage

- Endpoint URL: stored in the per-user `config.json` with owner-only file permissions.
- Personal MCP bearer token: stored in the operating system credential store.
- Supported secure stores: macOS Keychain, Windows Credential Manager, and Linux Secret Service/GNOME Keyring or KWallet.
- When no OS keyring is available (for example a headless Linux host), the wizard saves the token to a `token` file in the same owner-only config directory (`0600` on POSIX) so setup still completes. Remove that file or set `FORMESH_MCP_TOKEN` if you prefer not to keep it on disk.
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
