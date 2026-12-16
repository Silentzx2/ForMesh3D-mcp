# Architecture

## Overview

ForMesh3D MCP Bridge is a local protocol adapter between an MCP host and a remote ForMesh3D server.

The MCP host starts `fm3d` as a child process over STDIO. The bridge connects to one configured remote endpoint using the official MCP Python SDK Streamable HTTP client. It discovers the remote tool catalog and forwards tool calls without reimplementing backend behavior.

```text
MCP host
   |
   | MCP over STDIO
   v
fm3d local process
   |-- CLI and configuration
   |-- Local MCP server
   |-- Remote tool registry
   |-- Authenticated MCP client
   |
   | Streamable HTTP + Bearer token
   v
ForMesh3D remote /mcp
   |
   v
Existing API, scheduler, workers and storage
```

## Responsibility boundary

The bridge owns:

- Local STDIO transport and MCP host integration.
- Remote session setup and authentication.
- Remote tool catalog discovery, pagination, and bounded caching.
- Forwarding tool calls and preserving structured results.
- Local path handling for upload and download adapters.
- Local CLI, setup, agent registration, and credential configuration.

The remote ForMesh3D backend remains authoritative for:

- Tool implementations and input schemas.
- Model selection, model loading, and GPU placement.
- Job execution, scheduling, and resource admission.
- Workspaces, assets, persistence, and backend authorization.

This repository does not contain a second implementation of ForMesh3D domain logic. It does not run models, GPU workers, a local API server, a database, or a scheduler.

## Source layout

The Python modules are intentionally located directly under `src/`. There is no nested `src/formesh3d_mcp/` package directory. Setuptools includes the modules as top-level `py-modules`.

```text
src/
├── app.py              # STDIO application lifecycle
├── config.py           # Validated settings and credentials
├── entry.py            # Nuitka native entry point
├── errors.py           # Bridge-safe error types
├── main.py             # CLI and setup wizard
├── proxy_server.py     # Local MCP server and forwarding
├── remote_client.py    # Authenticated Streamable HTTP client
├── system_prompt.py    # Agent-facing instructions
├── tools.py            # Dynamic remote tool registry
└── version.py          # Package version
```

## Startup and request lifecycle

1. The CLI loads the configured remote endpoint and personal bearer token.
2. Environment variables take precedence over saved configuration.
3. A reusable asynchronous HTTP client is created with bearer authentication and bounded connection settings.
4. The MCP client initializes a Streamable HTTP session with the remote `/mcp` endpoint.
5. Remote `tools/list` pagination completes before local STDIO serving begins.
6. The local server exposes the remote catalog to the MCP host.
7. For `tools/call`, the bridge validates local argument size and forwards the tool name and arguments.
8. The remote result is validated against the MCP SDK models and returned without flattening structured content into plain text.
9. When STDIO closes, the remote session and HTTP client are closed.

Invalid authentication, unreachable endpoints, and unsupported protocol payloads are surfaced rather than hidden behind an empty tool list.

## Upload path

The local upload adapter accepts a readable local path or `file://` URI.

For the metadata-based upload contract:

1. The bridge inspects the local file and derives its supported media type.
2. It requests a short-lived upload ticket from the remote tool.
3. It validates the ticket path, token, and expected size.
4. It streams the file to the same backend origin in 8 MiB chunks.
5. It returns the backend's upload result.

The upload ticket is single-use and expires after five minutes. The bridge does not automatically retry a failed or ambiguous upload.

A path-only `upload(file_path)` schema may receive the local path directly only when the remote service shares the local filesystem (loopback endpoint). For a remote endpoint, the bridge streams the file to the authenticated MCP `/upload` transfer route and does not expose a local path to the remote host.

## Download path

The local download adapter accepts a backend `file_id` and a local destination path.

1. It requests download metadata from the remote tool.
2. It validates that the returned URL maps to the exact expected backend route.
3. It streams from the configured MCP origin into a temporary file beside the destination.
4. It validates the metadata byte count, SHA-256 digest, Content-Length when present, and maximum size.
5. It atomically publishes the completed file without overwriting an existing destination.

The download proxy route requires the personal MCP Bearer token. The bridge sends that token when streaming from the configured MCP origin, and the remote server keeps the backend API credential server-side. Deploy the MCP endpoint behind a trusted HTTPS reverse proxy. Other remote tools are forwarded from the live catalog, including LOD, collision, texture bake, and game engine export operations; routes returned by `get_baked_map_route` or `export_engine_package` are authenticated relative paths fetched from the same origin and never carry binary content in MCP JSON.

## Credential lifecycle

The setup wizard validates the remote endpoint and token before saving configuration.

At runtime, the bridge supports environment overrides and the current per-user `.env` configuration. Legacy keyring and token-file entries remain supported for existing installations. Refer to [Configuration](CONFIGURATION.md) for the exact resolution behavior and local paths.

The token is not written to MCP client configuration or normal logs. Do not copy credentials into source files, issues, or pull requests.

## Execution semantics

- **Bounded concurrency:** remote tool calls are limited by `FORMESH_MCP_MAX_CONCURRENT_CALLS`.
- **Catalog caching:** remote tool discovery is cached in memory and refreshed as required.
- **Schema fidelity:** unknown fields that cannot be represented by the local MCP SDK fail visibly.
- **No automatic replay:** after an ambiguous timeout or disconnect, the bridge does not resend a tool call. Check remote job or workspace state before retrying.
- **Payload limits:** tool arguments and results are bounded. File downloads stream to disk rather than passing file bytes through MCP results.
- **Protocol output:** STDOUT is reserved for MCP messages; diagnostic logging uses STDERR.

## Native executable

During setup, the bridge may attempt a Nuitka standalone build on the current machine. A compatible C compiler is required. If compilation fails or is unavailable, the Python launcher remains available.

Native compilation can reduce local Python startup and import overhead. It does not improve network latency, remote scheduling, or GPU execution time.
