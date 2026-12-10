# Security Policy

## Reporting a vulnerability

Do not open a public issue containing credentials, private endpoint details or an exploitable proof of concept. Contact the repository owner privately through GitHub's repository security reporting feature where available, or email the maintainer directly.

We aim to acknowledge reports within 72 hours and provide a mitigation timeline within 7 days for validated issues.

## Supported versions

| Version | Supported |
|---------|-----------|
| 1.0.x   | ✅ Active  |
| < 1.0   | ❌ Development only |

## Security boundaries

### Credential storage

- **Endpoint URL**: saved in per-user `config.json` with owner-only permissions (`0600` on POSIX).
- **Personal MCP bearer token**: stored in the operating system keyring (macOS Keychain, Windows Credential Manager, or Linux Secret Service/KWallet).
- **Keyring fallback**: when no OS keyring backend is available (e.g., headless Linux without a Secret Service session), the token is written to a `token` file in the same owner-only config directory (`0600` on POSIX) so setup can complete. Remove that file or set `FORMESH_MCP_TOKEN` if you prefer not to keep it on disk.
- **Environment overrides**: optional `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` override stored values for managed deployments. These are read from the process environment only; the bridge does not search `.env` files.
- **Never stored**: the backend-internal `P3D_API_KEY` is never requested, stored, or forwarded by this bridge.

### Transport security

- The endpoint must use HTTPS unless it is a loopback development address (`localhost`, `127.0.0.1`, `::1`).
- The bearer token is sent only in the `Authorization: Bearer` header.
- The token is never logged, never written to `config.json`, and never forwarded across cross-origin redirects (`follow_redirects=False` on `httpx2.AsyncClient` so the MCP SDK enforces same-origin policy).
- HTTP connection pool uses certificate verification by default.

### Runtime behavior

- STDOUT is reserved for MCP protocol traffic during bridge operation; diagnostics go to STDERR only.
- No automatic replay of a `tools/call` after an ambiguous timeout or disconnect — a remote state-changing operation may already have been accepted. The caller must inspect the ForMesh3D job/workspace before retrying.
- Concurrent calls are bounded (default 8) with configurable payload limits to prevent resource exhaustion.

### Local file permissions

- The configuration directory (`~/.config/formesh3d/`) is created with owner-only permissions where supported.
- `config.json` is written atomically with mode `0600` on POSIX systems.
- Agent registration helpers write MCP client config files with owner-only permissions and keep a `.bak` of the original.

### MCP protocol

- The bridge forwards the live remote tool catalog exactly as returned by `tools/list`. It does not add, remove, or modify tool schemas.
- Remote `CallToolResult` is validated against the MCP SDK's typed model and forwarded without flattening into text.
- Unsupported remote schema/result fields fail visibly rather than being silently discarded.

## Threat model

| Threat | Mitigation |
|--------|------------|
| Token theft from config | Token never in `config.json`; OS keyring or `0600` file only |
| Token in shell history | Setup wizard masks input; non-interactive mode reads from env/args only |
| Token in client config | Agent registration writes command only (`fm3d`); token resolved at runtime |
| MITM on remote endpoint | HTTPS enforced for non-loopback; cert verification enabled |
| Cross-origin redirect leak | `follow_redirects=False` on HTTP client |
| Ambiguous failure replay | Bridge never auto-replays; caller must check remote state |
| Large payload DoS | Configurable `max_argument_bytes` (default 4 MiB) and `max_result_bytes` (default 32 MiB) |
| Unauthorized MCP access | Remote `/mcp` returns 404 without valid Bearer token (`FORMESH_MCP_ENABLED=false` locks entirely) |

## Secure deployment checklist

- [ ] Use HTTPS for the remote MCP endpoint (terminate TLS at reverse proxy if needed)
- [ ] Set `FORMESH_MCP_ENABLED=true` and generate a strong personal token via the ForMesh3D header card
- [ ] Restrict `FORMESH_MCP_ALLOWED_HOSTS` and `FORMESH_MCP_ALLOWED_ORIGINS` on the server
- [ ] Do not expose the raw MCP listener port (8765) publicly; use a trusted reverse proxy
- [ ] Keep the ForMesh3D web UI private (token management POSTs have same-origin CSRF protection only)
- [ ] Rotate the MCP token periodically via the header card's **Rotate Token** action
- [ ] On headless Linux, prefer setting `FORMESH_MCP_TOKEN` in the deployment environment over the `token` file fallback

## Disclosure timeline

1. Report received → acknowledge within 72 hours
2. Validation → confirm within 7 days
3. Fix development → target next patch release
4. Coordinated disclosure → publish advisory after fix is available