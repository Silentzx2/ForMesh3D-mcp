# Security policy

## Reporting a vulnerability

Do not open a public issue containing credentials, private endpoint details or an exploitable proof of concept. Contact the repository owner privately through GitHub's repository security reporting feature where available.

## Security boundaries

- The endpoint URL is saved in per-user `config.json` with owner-only permissions (`0600` on POSIX); the personal bearer token is stored in the operating system keyring (macOS Keychain, Windows Credential Manager, or Linux Secret Service/KWallet). If no keyring backend is available, the token is written to a `token` file in the same owner-only config directory (`0600` on POSIX) instead. Optional `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` environment variables override stored values for managed deployments.
- The endpoint must use HTTPS unless it is a loopback development address.
- The bearer token is sent only in the `Authorization: Bearer` header, is never logged or written to `config.json`, and is never forwarded across cross-origin redirects (`follow_redirects=False` on `httpx2.AsyncClient` so the MCP SDK enforces same-origin redirects).
- The bridge never requests, stores, or forwards the backend-internal `P3D_API_KEY`.
- The bridge does not accept caller-controlled URLs, perform arbitrary HTTP requests, access the local filesystem for remote operations, or execute shell commands based on remote data.
- Remote tool metadata and results are treated as untrusted protocol data.
- Tool calls are never automatically replayed after ambiguous transport failures.
- The local process enforces bounded concurrency, catalog pagination, SSE event sizes, and JSON payload sizes.

The remote ForMesh3D server remains responsible for authentication, authorization, workspace access and backend-side validation.
