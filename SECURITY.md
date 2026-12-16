# Security Policy

## Supported release

| Version | Support |
|---|---|
| 1.0.x | Active |
| Earlier development versions | No security support |

Use the latest available source from the default branch when installing.

## Reporting a vulnerability

Do not open a public issue containing credentials, private endpoint details, or an exploitable proof of concept.

Report vulnerabilities privately through the repository's GitHub Security Advisories feature where available. Include the affected version, impact, reproduction steps, and any relevant logs after removing secrets.

The maintainers aim to acknowledge reports within 72 hours and provide an initial mitigation timeline within 7 days for validated reports.

## Security boundaries

ForMesh3D MCP Bridge is a local protocol client. It authenticates to a remote ForMesh3D MCP endpoint and forwards tool requests. The remote server remains responsible for authorization and backend operations.

### Credentials

- The personal MCP bearer token is stored in the per-user configuration area.
- POSIX credential directories and files use owner-only permissions where supported.
- Environment variables `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` can override saved configuration.
- Existing installations may still resolve credentials from legacy keyring or token-file storage.
- The bridge does not request, store, or forward the backend-internal `P3D_API_KEY`.
- Credentials must not be committed, printed, or copied into MCP client JSON.

### Transport

- HTTPS is required for remote endpoints.
- Plain HTTP is allowed only for loopback development addresses.
- Authenticated requests use the bearer token in the Authorization header.
- Authenticated HTTP redirects are not followed across origins.
- TLS certificate verification remains enabled by default.

### Tool execution

- The bridge forwards the remote tool catalog and validates typed MCP responses.
- Unsupported schema or result fields fail visibly.
- Concurrent calls and payload sizes are bounded.
- A remote call is not automatically replayed after an ambiguous timeout or disconnect. The remote operation may already have been accepted; check the job or workspace before retrying.
- STDOUT is reserved for MCP protocol traffic. Diagnostics go to STDERR.

### File transfers

- Uploads accept local file paths or local `file://` URIs. Remote servers must receive bytes through the supported streamed upload route; a local path is not forwarded to a remote host.
- Streamed uploads use a short-lived, single-use upload ticket when the backend supports the metadata upload contract, or the authenticated MCP transfer route for the current `upload(file_path)` contract.
- Downloads validate the exact backend route, file size, and SHA-256 digest before publishing the completed local file.
- Downloads do not overwrite an existing destination.
- The MCP download route requires the personal MCP Bearer token; the remote server keeps its backend API credential server-side. Keep the MCP endpoint behind a trusted HTTPS reverse proxy. Baked map and engine package routes returned by new remote tools use the same authenticated relative-route pattern and never carry bytes in MCP JSON.

## Threat model

| Threat | Mitigation |
|---|---|
| Token exposed in client config | Agent registration writes only the local command |
| Token exposed in logs | Credentials are excluded from normal diagnostic messages |
| Network interception | HTTPS and certificate verification for remote endpoints |
| Cross-origin credential leakage | Authenticated redirects are not followed |
| Duplicate state-changing operation | No automatic replay after ambiguous failure |
| Malformed remote data | Typed schema and result validation |
| Excessive payloads or concurrency | Configurable limits |
| Partial or modified downloads | Temporary file, exact byte count, SHA-256 verification, and atomic publication |
| Local destination overwrite | Existing destinations are rejected |

## Secure deployment checklist

- [ ] Use HTTPS for the remote MCP endpoint.
- [ ] Keep the ForMesh3D backend behind a trusted reverse proxy.
- [ ] Enable the server's MCP authentication controls and issue a personal token.
- [ ] Restrict the backend's allowed hosts and origins according to its deployment requirements.
- [ ] Do not expose the raw MCP listener directly to the public internet.
- [ ] Keep token material out of shell history, source control, and client configuration.
- [ ] Rotate the personal MCP token when it may have been exposed.
- [ ] Prefer an environment-based secret manager for headless deployments.
- [ ] Keep the MCP Bearer token private and fetch authenticated relative transfer routes only over HTTPS from the configured MCP origin.

## Disclosure process

1. The report is acknowledged.
2. The maintainer validates the reported behavior and impact.
3. A mitigation or fix is prepared.
4. A coordinated disclosure is published after a fix is available.
