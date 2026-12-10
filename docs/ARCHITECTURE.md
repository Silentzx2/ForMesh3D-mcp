# Architecture

## Responsibility boundary

`fm3d` is a local protocol bridge. An MCP host launches it as a child process using STDIO. The bridge connects to one configured ForMesh3D remote endpoint using the official MCP Python SDK's Streamable HTTP client and forwards the remote tool catalog and tool calls.

```text
Local MCP Host
    │ STDIO
    ▼
fm3d (local native/Python executable)
  ├─ CLI + secure first-run setup
  ├─ low-level MCP Server
  ├─ remote Tool Registry (cache + pagination)
  └─ authenticated MCP Client
       │ Streamable HTTP + Bearer token
       ▼
ForMesh3D remote /mcp
       │
       ▼
Existing ForMesh3D API / scheduler / workers / storage
```

The ForMesh3D backend remains authoritative for:
- Tool implementations, model schemas, GPU placement
- Jobs, workspaces, assets and persistence
- Scheduler decisions, resource admission, multi-GPU allocation

This repository contains **no second implementation** of ForMesh3D domain logic.

## Source layout

All Python modules are directly under `src/`; there is intentionally no nested `src/formesh3d_mcp/` package directory. The distribution is built as top-level Python modules using setuptools `py-modules`. The CLI has two public executable names: `fm3d` and `formesh3d`.

```
src/
├── app.py              # STDIO application lifecycle
├── config.py           # Validated settings + OS keyring config
├── entry.py            # Nuitka native entry point
├── errors.py           # Bridge-safe error types
├── main.py             # CLI + interactive setup wizard
├── proxy_server.py     # Local MCP server wrapping remote client
├── remote_client.py    # Authenticated Streamable HTTP MCP client
├── system_prompt.py    # Agent guidance injected via initialize.instructions
├── tools.py            # Dynamic bounded proxy for remote tool catalog
└── version.py          # Package version
```

## Request lifecycle

1. The CLI loads endpoint configuration and retrieves the bearer token from the OS keyring, falling back to a `token` file when no keyring backend exists (environment overrides are available for managed setups).
2. A single `httpx2.AsyncClient` is created with bearer auth, bounded connection pool and separate connect/read timeouts.
3. The official MCP `Client` initializes a Streamable HTTP session and negotiates the protocol.
4. Initial remote `tools/list` pagination completes before local STDIO starts. Invalid authentication, unreachable endpoints or unsupported schemas fail startup.
5. The local low-level `Server` answers `tools/list` from the cached remote catalog.
6. For `tools/call`, the bridge validates local payload limits and forwards the exact tool name and arguments to the remote server.
7. The remote `CallToolResult` is validated and forwarded. It is not flattened into text.
8. When STDIO closes, the remote session and HTTP client are closed.

## Credential lifecycle

The setup wizard probes the endpoint before storing credentials. Endpoint configuration is saved in an owner-only local JSON file; the bearer token is stored using an OS credential manager via Python Keyring, or in an owner-only `token` file in the same directory when no keyring backend exists. Token rotation validates the new token before replacing the existing entry.

**Resolution order at runtime:**
1. `FORMESH_MCP_URL` / `FORMESH_MCP_TOKEN` environment variables
2. `~/.config/formesh3d/.env` (owner-only, human-edited)
3. OS keyring entry (service: "ForMesh3D MCP Bridge", username: "remote-bearer-token")
4. `~/.config/formesh3d/token` file (`0600`)

The token is never written to `config.json`, shell history, MCP client JSON, or logs.

## Performance model

The bridge uses async handlers, one long-lived remote session and an HTTP connection pool reused across calls. A Nuitka standalone binary is built locally during setup when a native C toolchain is available. Keyring backend modules and their distribution metadata are bundled explicitly because the OS backend is discovered at runtime.

Native compilation can reduce Python startup/import overhead; it **cannot** reduce the remote service's network latency, queue time, or GPU execution time. End-to-end speed claims require measured benchmarks against a real remote server.

## Tool execution semantics

- **Bounded concurrency**: default 8 simultaneous remote calls, configurable via `FORMESH_MCP_MAX_CONCURRENT_CALLS`.
- **No automatic replay**: after a timeout or disconnect, the bridge does not replay the tool call because a remote state-changing operation may already have been accepted. The caller must check the ForMesh3D job/workspace state before retrying.
- **Schema fidelity**: unsupported remote schema/result fields fail visibly rather than being silently discarded. The bridge validates the remote `CallToolResult` against the MCP SDK's typed model.
- **Payload limits**: configurable `max_argument_bytes` (default 4 MiB) and `max_result_bytes` (default 32 MiB, retained for the 5 MiB Base64 thumbnail result). Asset downloads bypass MCP result payloads and stream directly to local disk over HTTPS in 8 MiB chunks. The existing backend route has no per-download ticket or MCP bearer check; keep it behind the trusted HTTPS reverse proxy.

## Non-goals

- No local model/GPU execution, CUDA, PyTorch or checkpoints.
- No second FastAPI service, database, Redis queue or worker.
- No duplicate ForMesh3D tool business logic.
- No local HTTP listener; local transport is STDIO only.
- No workspace/file/asset management — all persistence is remote.
- No model selection logic beyond forwarding backend readiness metadata.