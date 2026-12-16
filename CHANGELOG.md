# Changelog

All notable project changes are recorded here.

This changelog follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- Agent guidance now covers LOD, collision, texture bake, and game engine export remote tools, including authenticated relative routes for baked PNG maps and `.zip` packages.
- Documentation now matches the authenticated MCP upload/download proxy contract, including personal bearer token use and server-side backend credential isolation.

## [1.0.0] - 2026-12-10

First public release of the ForMesh3D MCP Bridge.

### Added

- Local STDIO MCP server exposed through the `fm3d` and `formesh3d` commands.
- Remote tool discovery and forwarding through the official MCP Python SDK Streamable HTTP client.
- First-run setup wizard that validates the remote endpoint and personal bearer token.
- Persistent local configuration with environment overrides and backward-compatible credential lookup.
- OS keyring support with a restricted-permission token-file fallback for headless systems.
- Bounded tool catalog caching, remote pagination, configurable concurrency, payload limits, and timeouts.
- Agent registration helpers for OpenCode, Claude Code, Claude Desktop, Cursor, Antigravity, Windsurf, and Gemini CLI.
- Optional Nuitka standalone build during setup when a compatible native compiler is available.
- Direct streamed upload and download adapters for local image and mesh files.
- Download integrity validation using exact file size and SHA-256 metadata.
- Installer lifecycle commands for install, update, reinstall, and removal.

### Changed

- Agent instructions now describe tool selection, readiness checks, job and workspace handling, and safe call ordering.
- Remote tool schemas and structured results are forwarded without maintaining a duplicate backend catalog.
- Upload and download use local filesystem paths while transferring file bytes directly over HTTPS.

### Fixed

- Credential handling during concurrent setup attempts.
- Terminal restoration after an interrupted setup wizard.
- Upload path handling for remote endpoints.
- Download route validation, streamed byte accounting, and integrity checks.
- Protection against overwriting an existing local download destination.

### Security

- Remote endpoints require HTTPS unless they use loopback for local development.
- Credentials are not included in MCP client configuration or normal logs.
- Local credential files use owner-only permissions on POSIX systems.
- Cross-origin redirects are not followed for authenticated requests.
- Ambiguous remote tool calls are not replayed automatically.

## Earlier development

The pre-release development history is retained in the repository's Git history. Version 1.0.0 is the first documented public release.

[1.0.0]: https://github.com/Silentzx2/ForMesh3D-mcp/releases/tag/v1.0.0
