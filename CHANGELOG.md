# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] — 2026-12-10

### Added
- **Installer lifecycle and keyring fallback**: `fm3d --update`, `fm3d --reinstall`, `fm3d --uninstall`; `install.sh` gained `install|update|reinstall|rm` modes with `rm` removing executables, source checkout, saved settings, and token.
- Persistent git clone at `~/.local/share/formesh3d/source` (fetch + checkout on re-run) instead of a temporary archive; installs from the local checkout when run inside one; clears stale uv build cache so same-version edits are rebuilt.
- Setup prompts are masked (`*` per character) and Ctrl+C during setup restores the terminal and rolls back a partially written endpoint/token.
- Token storage falls back to an owner-only `0600` `token` file when no OS keyring is available (headless Linux), including when the keyring backend exists but its service is unreachable.
- Centered, width-capped setup banner and a terminal clear before the wizard.
- Installer installs `gnome-keyring` on Linux when passwordless `apt-get` is available.
- **Production-ready STDIO bridge**: local STDIO MCP server (`fm3d` / `formesh3d`) exposing the live remote tool catalog via the official MCP Python SDK Streamable HTTP client.
- Secure first-run setup wizard validating remote endpoint and token before persisting credentials.
- OS keyring-backed token storage (macOS Keychain, Windows Credential Manager, Linux Secret Service/KWallet) with `token` file fallback.
- Bounded in-memory tool catalog cache with remote pagination.
- Configurable concurrency limits, payload caps, and timeouts.
- Nuitka standalone binary build during setup when a native C toolchain is available.
- Agent registration helpers for OpenCode, Claude Code, Cursor, Antigravity, Windsurf, Gemini CLI, and Claude Desktop.
- MCP `initialize.instructions` injection with agent-facing system prompt covering tool selection, readiness checks, pipeline orchestration, ID semantics, error handling, and parallel/sequential call rules.

### Changed
- **MCP system prompt hardened** with explicit first-attempt argument names, workflow graph shape, and parallel-vs-sequential call rules to improve agent first-call success rate.
- Upgraded to MCP SDK `2.3.0+` (Streamable HTTP transport) and `httpx2`.

### Fixed
- Credential race conditions during concurrent setup attempts.
- Partial terminal state restoration on interrupted wizard.
- Native build bundling of keyring backend modules for headless Linux.

### Security
- Token never written to `config.json`, client config, shell history, or logs.
- HTTPS enforced for non-loopback endpoints; same-origin redirect restriction.
- Owner-only file permissions (`0600` on POSIX) for all stored credentials.

## [0.1.0] — 2025-XX-XX (initial development)

### Added
- Initial STDIO bridge prototype forwarding remote MCP tool catalog.
- Basic `install.sh` with uv-based installation.
- Minimal CLI with `--setup`, `--endpoint`, `--token`, `--status`.

---

**Note:** This project uses calendar-inspired versioning for the 1.x series. Breaking changes to the MCP tool catalog are driven by the remote ForMesh3D server, not this bridge.