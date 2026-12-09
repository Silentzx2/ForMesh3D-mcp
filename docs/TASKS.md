# ForMesh3D MCP — Architecture & Implementation Plan

**Document status:** Proposed technical plan; implementation has not started  
**Target repository:** `Silentzx2/ForMesh3D-MCP` (proposed; confirm after repository creation)  
**Package/distribution name:** `formesh3d-mcp` (proposed; verify PyPI name availability before publishing)  
**CLI command:** `formesh3d-mcp`  
**Primary goal:** Make the existing ForMesh3D remote MCP server installable and usable by MCP-compatible AI agents through a local STDIO package.

---

## 1. Executive Summary

Build a small, independently installable Python MCP package in a **new GitHub repository**. The package will run locally as an MCP server over **STDIO**, connect to the existing ForMesh3D remote MCP endpoint over **Streamable HTTP**, discover the remote tools, and forward agent tool calls to the existing server.

The package is a transport bridge/proxy. It is **not** a second 3D backend, a new MCP client for AI agents, or a graphical UI.

The existing ForMesh3D repository remains responsible for:

- The FastAPI/backend application.
- The existing remote MCP server and `/mcp` endpoint.
- MCP tool implementations and business logic.
- Workspace operations and job handling.
- Model loading, GPU execution, and the 3D generation pipeline.
- Server-side MCP token generation and validation.

The new `ForMesh3D-MCP` repository is responsible for:

- A local STDIO MCP server that AI agents can launch.
- An MCP client connection to the remote ForMesh3D server.
- Secure configuration of server URL and bearer token.
- Dynamic tool discovery and faithful tool-call/result forwarding.
- CLI entry point, packaging, tests, documentation, CI, and releases.

**Core rule: implement the bridge once; do not copy or reimplement ForMesh3D tool business logic.**

## 2. Product Outcome

A user should be able to:

1. Install `uv` (or use another supported Python package installer).
2. Add the ForMesh3D MCP server to Cursor, Claude Code, VS Code, or another compatible MCP host.
3. Supply their ForMesh3D remote MCP URL and personal MCP bearer token.
4. Let the AI agent launch `formesh3d-mcp` locally over STDIO.
5. Have the agent discover the tools currently exposed by the remote ForMesh3D MCP server.
6. Ask the agent to call those tools.
7. Receive the remote result through the local MCP process.

The user’s computer runs only the small bridge package. **3D models and GPU workloads remain on the configured ForMesh3D server.**

## 3. Architecture Decision

### 3.1 Selected architecture: local STDIO-to-remote-MCP bridge

```text
┌───────────────────────────────────────────────┐
│ Cursor / Claude Code / VS Code / MCP Host     │
│ Built-in MCP Client                           │
└──────────────────────┬────────────────────────┘
                       │ MCP over STDIO
                       ▼
┌───────────────────────────────────────────────┐
│ ForMesh3D MCP Package (local process)          │
│                                               │
│  - STDIO MCP Server                            │
│  - Dynamic remote tool registry                │
│  - Remote MCP Client                           │
│  - URL/token configuration                     │
└──────────────────────┬────────────────────────┘
                       │ MCP Streamable HTTP
                       │ Authorization: Bearer …
                       ▼
┌───────────────────────────────────────────────┐
│ Existing ForMesh3D Remote MCP Server           │
│ Existing `/mcp` endpoint                       │
└──────────────────────┬────────────────────────┘
                       ▼
┌───────────────────────────────────────────────┐
│ Existing ForMesh3D Backend / GPU Pipeline      │
│ Jobs · Models · Workspace · 3D Generation       │
└───────────────────────────────────────────────┘
```

### 3.2 Why this architecture

- The remote MCP server already owns the ForMesh3D tools and their behavior.
- The new package only needs to expose those tools to local MCP clients and forward calls.
- There is one source of truth for tool names, descriptions, schemas, and business logic.
- The package can be versioned and released independently from the GPU backend.
- The package does not need model weights, CUDA, PyTorch, or the complete ForMesh3D repository.
- The package can support a user’s own/self-hosted ForMesh3D server by accepting a configurable endpoint.

### 3.3 Rejected alternatives for the first release

**Reimplement all tools in the package:** rejected because it duplicates backend logic and causes schema drift.

**Move generation logic into the package:** rejected because it would require local model/runtime dependencies and would contradict the remote GPU architecture.

**Build a custom MCP client inside Cursor/Claude/VS Code:** rejected because those products already act as MCP hosts/clients.

**Build a standalone graphical UI:** out of scope. The integration is an installable MCP server package, not a UI application.

**Rewrite the bridge in Rust or Node solely for speed:** not recommended for v1. The bridge is predominantly network-I/O-bound; remote network and GPU execution dominate latency. An async Python process avoids blocking I/O and matches the existing server ecosystem. Reconsider another language only if measured benchmarks demonstrate a real bottleneck.

## 4. Recommended Technology Stack

| Area | Selection | Reason |
|---|---|---|
| Language | Python `>=3.11` | Required by the current official MCP Python SDK; aligns with the existing ForMesh3D backend ecosystem. |
| MCP protocol | Official `mcp` Python SDK 2.x | Official client/server implementation with STDIO and Streamable HTTP transports. |
| Remote HTTP transport | SDK Streamable HTTP transport + `httpx2.AsyncClient` | Async HTTP, connection reuse, custom auth headers and timeout configuration. |
| Local MCP transport | Official SDK STDIO server transport | Direct compatibility with MCP hosts that launch local subprocess servers. |
| Async runtime | `asyncio` / SDK-supported AnyIO internals | Non-blocking remote calls and concurrent tool handling. Do not introduce a second async framework. |
| Project/dependency manager | `uv` | Fast resolver, reproducible lockfile, isolated development environment, build and publish commands. |
| Build backend | `uv_build` | Native, fast build backend suited to a pure-Python package. Use `hatchling` only if future packaging needs exceed `uv_build` capabilities. |
| Test framework | `pytest` + `pytest-asyncio` | Async and synchronous unit/integration tests. |
| Lint/format | `ruff` | One fast tool for linting and formatting. |
| Static typing | `pyright` | Type checking for protocol objects, async handlers, and client/server boundaries. |
| CI/CD | GitHub Actions | Test, build, artifact validation, and trusted PyPI publishing. |
| Distribution | PyPI + `uvx` | Simple one-command execution without requiring users to clone the repository. |

### 4.1 MCP SDK version policy

At the time this plan was prepared, the official Python SDK release page identifies **v2.3.0** as the latest release. The SDK documentation states Python 3.11+ and documents `Client` for remote Streamable HTTP connections and local STDIO clients/servers.

Initial implementation should target the stable SDK 2.x API, starting from the verified release, then:

- Declare a compatible dependency range in `pyproject.toml` (for example, `mcp>=2.3.0,<3`).
- Commit `uv.lock` to pin the exact resolved versions used in development and CI.
- Pin/test `httpx2` consistently with the SDK; SDK v2.3.0 requires `httpx2>=2.10.0`.
- Do not mix SDK v1 imports/examples (`FastMCP`, old `ClientSession` patterns, old `streamablehttp_client` spelling) with v2 APIs.
- Re-check the official SDK release notes before implementation and before each dependency update.

The SDK and its API are external dependencies. Do not copy internal SDK implementation code into this repository.

### 4.2 Why the low-level SDK server is recommended

The local server needs to expose schemas received at runtime from a remote server. The SDK’s low-level `Server` interface supports explicit `tools/list` and `tools/call` handlers and protocol `Tool` objects with JSON schemas. This is a better fit for a transparent proxy than rebuilding every remote tool as a local Python function and asking decorators to infer a new schema.

Use the high-level `MCPServer` convenience API only if an implementation spike proves it can preserve all remote tool schemas and result types without lossy conversion. The default plan is the low-level server with explicit handlers.

## 5. Functional Requirements

### 5.1 Local STDIO MCP server

- Start as a child process launched by the MCP host.
- Implement the MCP protocol using the official SDK’s STDIO transport.
- Advertise the server identity as ForMesh3D MCP and report the package version.
- Expose remote ForMesh3D tools through `tools/list`.
- Forward `tools/call` requests to the configured remote MCP server.
- Support clean startup, cancellation, shutdown, and resource cleanup.
- Reserve stdout exclusively for MCP protocol traffic.
- Send diagnostics and logs to stderr.
- Do not use `print()` for normal diagnostics or write banners to stdout.

The current SDK has additional STDIO hardening, but application code must still keep protocol output and diagnostics separate.

### 5.2 Remote Streamable HTTP client

- Connect to the configured ForMesh3D MCP endpoint.
- Send the configured bearer token in the HTTP `Authorization` header.
- Perform MCP initialization and protocol negotiation through the SDK.
- Discover remote tools and handle paginated tool lists.
- Forward tool calls with the original tool name and arguments.
- Preserve the complete remote call result as far as the local SDK/protocol supports it.
- Maintain a reusable remote connection/session for the life of the local process where supported.
- Cleanly close the HTTP client and MCP session during shutdown.
- Reconnect for future operations after a detected transport/session failure, but do not silently replay an uncertain tool execution.

### 5.3 Dynamic tool discovery

Dynamic discovery is mandatory. Do not manually hardcode a duplicate tool catalog in the new repository.

Expected flow:

1. The local agent requests `tools/list`.
2. The bridge obtains the current remote tool catalog from the ForMesh3D MCP server.
3. It maps the remote tool definitions to local SDK `Tool` objects without intentionally changing their meaning.
4. The agent receives those tools through STDIO.
5. The bridge retains a name-to-remote-tool mapping for call forwarding.
6. On tool call, it forwards the original arguments to the remote tool with the same name.
7. It returns the remote `CallToolResult` to the local agent.

Preserve, where present and supported:

- Tool name and description.
- Input JSON Schema, required fields, optional fields, enums, arrays, nested objects, and constraints.
- Tool title and annotations.
- Icons and metadata (`_meta`).
- Output schema.
- Text, image, embedded resource, and other supported content blocks.
- `structuredContent` / structured result data.
- `isError` and error information.

Do not reduce all results to a string. Do not silently drop fields the proxy does not understand. Add compatibility tests for every protocol field the existing ForMesh3D server actually uses.

### 5.4 Tool registry refresh

- Do not query the remote tool catalog before every tool execution.
- Keep an in-memory tool registry/cache for the local process.
- Refresh the remote catalog when the local client requests a list and the cache is stale, and during initial connection.
- Use a short, configurable cache TTL (initial target: 30 seconds) unless the existing server provides reliable tool-list change notifications.
- Respect remote pagination and detect duplicate tool names or malformed schemas.
- If a call references an unknown local tool, refresh the catalog once before returning a clear unknown-tool error.
- If the remote catalog changes, the next refresh must reflect added/removed tools. Send a local `tools/list_changed` notification only if the selected SDK/protocol path supports it correctly; otherwise document that the client should refresh/reconnect to see changes.
- Do not poll continuously in the background for v1.

### 5.5 Resources and prompts

V1 scope is **all tools currently exposed by the existing ForMesh3D MCP server**. First audit whether the existing remote server also exposes MCP resources, prompts, or other capabilities.

- If it exposes none, do not invent local resources or prompts.
- If it does expose resources/prompts that are required for the ForMesh3D agent workflow, document them and add explicit proxy support as a separate scoped task.
- Do not advertise capabilities locally that the bridge cannot forward correctly.

## 6. Configuration and Authentication

### 6.1 Configuration interface

Recommended environment variables:

| Variable | Required | Description |
|---|---:|---|
| `FORMESH_MCP_URL` | Yes | Full remote Streamable HTTP MCP endpoint, including `/mcp` path. |
| `FORMESH_MCP_TOKEN` | Yes | User’s personal ForMesh3D MCP bearer token. |
| `FORMESH_MCP_CONNECT_TIMEOUT` | No | Optional connection timeout override. |
| `FORMESH_MCP_READ_TIMEOUT` | No | Optional long-running response/read timeout override. |
| `FORMESH_MCP_LOG_LEVEL` | No | Logging level; default should be `WARNING` or similarly quiet. |
| `FORMESH_MCP_TOOL_CACHE_TTL` | No | Tool registry cache TTL; initial default target 30 seconds. |

The final names and defaults must be cross-checked against the existing backend before implementation. Do not silently rename or conflict with existing configuration conventions.

Use environment variables supplied by the MCP host as the primary configuration mechanism. Avoid introducing a database or a mandatory local configuration file.

### 6.2 Authentication rules

- Send `Authorization: Bearer <FORMESH_MCP_TOKEN>` to the configured remote endpoint.
- The token is the user’s ForMesh3D MCP token, not the backend’s internal secret.
- **Never request, store, log, publish, or expose `P3D_API_KEY` in this package.** `P3D_API_KEY` remains server-internal.
- Never hardcode real URLs or secrets into source code, tests, examples, or releases.
- Never print the bearer token, include it in exceptions, or put it in telemetry.
- Do not pass the token as a CLI positional argument.
- Keep secrets out of command-line process listings where possible; use the MCP host’s `env` configuration or an inherited environment variable.
- Configuration errors must identify the missing variable without printing its value.
- Validate the URL: require a hostname and supported scheme; prefer HTTPS. Permit plain HTTP only for explicit local development (loopback) unless an explicit unsafe override is added and documented.
- Do not forward Authorization headers to a different origin after redirects. Use the SDK’s same-origin redirect behavior and configure the final canonical endpoint URL.
- Do not disable TLS verification in production.

Important deployment dependency: the existing server’s personal token generation/rotation and token persistence must be audited. A token stored only in an ephemeral container filesystem may be lost after container replacement unless that storage is persisted. This package cannot solve backend token persistence by itself.

### 6.3 Configuration precedence

For v1, keep configuration simple:

1. Environment variables provided directly by the MCP host.
2. No implicit reading of arbitrary project `.env` files.
3. No token fallback to a checked-in file or default secret.

Document how each MCP host passes environment variables. Do not silently inherit arbitrary shell environment variables beyond the host’s configured process environment.

## 7. Performance and Concurrency Requirements

“Blazing fast” must mean minimal overhead and efficient I/O, not adding an unnecessary technology stack.

- Use `async` handlers and async HTTP transport end-to-end.
- Reuse one long-lived remote MCP client/session and its HTTP connection pool while the local process is running.
- Do not create a new HTTP client or initialize a new MCP session for every tool call.
- Do not shell out to `curl`, `requests`, or another subprocess for remote calls.
- Do not add a database, Redis, Celery, or a local web server to this package.
- Do not load model files, CUDA, PyTorch, or other GPU dependencies locally.
- Support concurrent tool calls if the pinned SDK and the existing remote server support safe multiplexing.
- Use a configurable bounded concurrency limit to prevent local resource exhaustion; choose the initial default after verifying server capacity and SDK behavior.
- Do not serialize every tool call behind one global lock unless required by measured SDK/session constraints.
- Do not retry non-idempotent tool calls automatically after an ambiguous timeout or disconnect. A generation request may already have reached the backend; retrying could create duplicate jobs. Only retry clearly safe operations, such as connection setup or a read-only tool-list refresh, with bounded attempts.
- Forward cancellation when the SDK supports it and verify whether the remote backend cancels the actual job or only stops waiting for its response.
- Configure connection and read timeouts separately. The read timeout must be based on real ForMesh3D tool durations, not an arbitrary short HTTP default.
- Consider large payloads: audit input sizes and output content. The SDK v2.3.0 release notes document a default 1 MiB SSE event limit for clients and a 4 MiB request-body limit for Streamable HTTP servers. Verify whether current ForMesh3D tools can exceed either limit and configure the client/backend deliberately.

Performance acceptance is based on measurements: compare a direct remote MCP call with the same call routed through the local package. Record bridge overhead separately from remote queue time and GPU execution time. Do not claim a latency target without benchmark evidence.

## 8. Error Handling and Reliability

The bridge must fail clearly and safely for:

- Missing configuration.
- Invalid URL or unsupported scheme.
- DNS/TLS/connect failures.
- Invalid or rotated bearer token (401/403 or MCP auth error).
- Remote MCP initialization failure.
- Unsupported protocol version or incompatible capability.
- Remote server unavailable.
- Tool-list pagination failure or malformed tool schema.
- Unknown tool name.
- Invalid tool arguments.
- Remote tool execution error.
- Timeout, disconnect, or session expiry.
- Local cancellation and shutdown.

Rules:

- Preserve remote MCP errors and `isError` results when possible.
- Do not turn failed remote operations into success-shaped responses.
- Do not expose access tokens, internal filesystem paths, stack traces, or internal server secrets to the AI agent.
- Log technical diagnostics to stderr; keep user-facing protocol errors safe and actionable.
- Use typed internal exceptions for configuration, authentication, transport, protocol, and remote-tool errors.
- Keep stack traces available only in opt-in debug logs; redact all credentials.
- Shutdown must close the remote client/session and HTTP resources.

### 8.1 Retry/idempotency safety

A failed network response does not prove the remote generation request failed. Therefore:

- Never automatically replay a `tools/call` request after an ambiguous timeout/disconnect in v1.
- Return a clear “execution status may be unknown; check the ForMesh3D job/workspace before retrying” error when delivery is uncertain.
- Add retries for tool calls only in a future version if the backend provides and validates an idempotency key or operation-status recovery mechanism.

## 9. Proposed Repository Structure

Keep the package compact and separate responsibilities without unnecessary abstraction.

```text
ForMesh3D-MCP/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml
│   │   └── publish.yml
│   └── dependabot.yml
├── docs/
│   ├── architecture.md
│   ├── configuration.md
│   ├── development.md
│   └── troubleshooting.md
├── examples/
│   ├── cursor-mcp.json
│   ├── claude-code-mcp.json
│   └── vscode-mcp.json
├── src/
│   └── formesh3d_mcp/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── config.py
│       ├── app.py
│       ├── remote_client.py
│       ├── proxy_server.py
│       ├── tool_registry.py
│       ├── errors.py
│       └── py.typed
├── tests/
│   ├── unit/
│   │   ├── test_config.py
│   │   ├── test_tool_registry.py
│   │   └── test_errors.py
│   ├── integration/
│   │   ├── test_remote_discovery.py
│   │   ├── test_tool_forwarding.py
│   │   ├── test_result_fidelity.py
│   │   └── test_stdio_transport.py
│   └── conftest.py
├── .gitignore
├── .python-version
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
├── PLAN.md
├── README.md
├── pyproject.toml
└── uv.lock
```

This is the intended baseline, not a requirement to create empty modules. Adjust only when the implementation proves a simpler layout is better.

### 9.1 File responsibilities

| File | Responsibility |
|---|---|
| `__init__.py` | Package metadata/version export only; no startup side effects. |
| `__main__.py` | Enable `python -m formesh3d_mcp`; delegate to CLI. |
| `cli.py` | Parse minimal CLI options, load config, configure stderr logging, start app, map fatal errors to exit codes. |
| `config.py` | Read and validate environment configuration; redact secrets in representations/errors. |
| `app.py` | Own process lifecycle, create remote client and local server, start/stop resources. |
| `remote_client.py` | Wrap the official MCP `Client`, `httpx2.AsyncClient`, bearer auth, timeouts, lifecycle, and safe reconnection. |
| `proxy_server.py` | Implement local low-level MCP `Server` handlers for `tools/list` and `tools/call` over STDIO. |
| `tool_registry.py` | Remote tool discovery, pagination, cache/TTL, schema mapping, name mapping, and refresh behavior. |
| `errors.py` | Typed internal exceptions and safe conversion to MCP tool errors. |
| `tests/` | Unit, in-memory protocol, Streamable HTTP, forwarding, fidelity, and real STDIO subprocess tests. |
| `docs/` | Architecture, secure setup, supported clients, development, and troubleshooting. |

## 10. Package Metadata and Commands

Proposed package metadata:

- Distribution: `formesh3d-mcp` (confirm PyPI availability first).
- Import package: `formesh3d_mcp`.
- Console command: `formesh3d-mcp`.
- Python requirement: `>=3.11`.
- Runtime dependencies: official `mcp` SDK 2.x and `httpx2` only if directly imported for custom HTTP client/auth configuration. Keep dependencies minimal.
- Build backend: `uv_build` for the pure-Python package.

Proposed developer commands:

```bash
# Install/sync the locked development environment
uv sync --locked

# Run tests
uv run pytest

# Lint and format checks
uv run ruff check .
uv run ruff format --check .

# Static type checking
uv run pyright

# Build sdist and wheel
uv build --no-sources

# Inspect dependency tree
uv tree
```

After the package is published and the name is confirmed, the intended one-command launch is:

```bash
uvx --from formesh3d-mcp formesh3d-mcp
```

MCP host configuration should launch that command and set `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` in the host’s environment configuration. Exact JSON formats must be verified against the current official documentation of each supported host before being included in the README.

Also document direct installation through `pip`/`pipx` as an alternative, but optimize the primary onboarding path for `uvx`.

## 11. AI Agent Compatibility

Provide verified setup examples for:

- Cursor.
- Claude Code.
- VS Code MCP support.
- A generic MCP client using STDIO.

For each host, document:

- Where to add an MCP server configuration.
- Command and arguments.
- Environment variables.
- How to restart/reload the MCP server.
- How to verify the ForMesh3D tools are visible.
- How to diagnose connection/authentication failures.

Do not assume all clients use the same configuration file or JSON shape. Verify each supported host’s current docs during implementation. Examples must use placeholder token values, never real secrets.

The package should not depend on agent-specific SDKs or agent-specific code. It implements the standard MCP server interface; each agent remains responsible for its own MCP client behavior.

## 12. Security Requirements

- Bearer token only through environment configuration or an explicitly supported secure host mechanism.
- No credential persistence by the package in v1.
- No token in logs, trace attributes, exception text, crash reports, or test snapshots.
- HTTPS by default; HTTP only for loopback development unless consciously overridden.
- Validate URLs and do not forward credentials across origins.
- Respect TLS certificate verification.
- No arbitrary shell execution, subprocess calls, or code execution based on remote tool data.
- Treat remote tool descriptions, arguments, and results as untrusted data, not as instructions to the package.
- Enforce reasonable local concurrency and payload limits.
- Avoid collecting telemetry or user content in v1.
- Keep dependencies minimal and update them through reviewed dependency changes.
- Use GitHub secret scanning and Dependabot where available.

## 13. Testing Strategy

### 13.1 Configuration tests

- Valid URL and token.
- Missing URL.
- Missing token.
- Invalid URL/scheme.
- Loopback HTTP development mode.
- Timeout and cache TTL parsing.
- Error and object representations never reveal the token.

### 13.2 Tool discovery tests

- Empty remote tool list.
- One and multiple tools.
- Pagination across multiple pages.
- Complex nested JSON schemas.
- Required and optional parameters.
- Tool annotations, metadata, icons, and output schemas.
- Duplicate names and malformed remote responses.
- Cache hit, cache expiry, forced refresh, and removed/added tools.

### 13.3 Forwarding tests

- Tool name and arguments forwarded exactly.
- Structured content is preserved.
- Text and image content are preserved.
- Error result and `isError` flag are preserved.
- Remote authentication errors are represented safely.
- Unknown tool does not call the backend.
- A remote call is not replayed after an ambiguous timeout.
- Concurrent tool calls do not corrupt request/result association.
- Cancellation behavior is verified.

### 13.4 Transport and lifecycle tests

- STDIO initialize/list/call flow.
- stdout contains only valid protocol output.
- Logs are emitted to stderr.
- Startup with missing/invalid config exits with a useful non-secret error.
- Graceful shutdown closes HTTP/MCP resources.
- Remote disconnect and subsequent reconnect behavior.
- Session expiry behavior.
- Protocol version negotiation.

### 13.5 Compatibility tests

Build a test remote MCP server that mimics the real ForMesh3D server’s actual tools and result shapes. Then test the local package against it over real Streamable HTTP and STDIO.

Before release, run a manual test using an MCP Inspector or an actual supported agent. Confirm that tools are visible and that at least one safe test tool can be called end-to-end.

### 13.6 Packaging tests

- Build both wheel and sdist.
- Install the wheel into a clean virtual environment with no source checkout.
- Execute the installed console command.
- Verify package imports do not require the ForMesh3D backend repository.
- Verify no CUDA/PyTorch/3D model dependencies are installed.
- Verify `uvx --from <package> <command>` works after publishing to a test or production PyPI release.

### 13.7 Cross-platform tests

At minimum test the minimum supported Python version and the latest SDK-supported Python version on Linux, Windows, and macOS. Confirm STDIO behavior on Windows because subprocess pipe behavior differs from POSIX.

## 14. CI, Release, and Distribution

### CI workflow

On pull requests and pushes:

1. Set up supported Python versions and `uv`.
2. Run `uv sync --locked`.
3. Run Ruff lint and format checks.
4. Run Pyright.
5. Run all unit and integration tests.
6. Build sdist and wheel using `uv build --no-sources`.
7. Install the wheel into a clean environment and run a CLI smoke test.
8. Optionally run dependency vulnerability checks.

### Release workflow

- Use semantic versioning: `MAJOR.MINOR.PATCH`.
- Publish only from a protected release tag.
- Use PyPI Trusted Publishing/OIDC from GitHub Actions where supported; do not store a long-lived PyPI password/token in repository files.
- Build and validate artifacts before publishing.
- Publish changelog and GitHub Release notes.
- Verify install from PyPI using a clean environment and the documented `uvx` command.
- Consider submitting the package metadata to the official MCP Registry after the package is stable and publicly installable.

Do not publish under an unverified or unavailable distribution name. Check package-name availability and ownership before the first release.

## 15. Existing ForMesh3D Repository Audit — Mandatory Before Coding

The new repository cannot safely be implemented until the existing backend is inspected. The audit must verify facts against the actual `dev` branch/source, not assumptions from this document.

Inspect and record:

1. Exact MCP directory and module structure.
2. MCP SDK version and dependency constraints.
3. How the remote `/mcp` route is mounted and which transport it uses.
4. Whether the endpoint is reachable externally over HTTPS.
5. Exact bearer header format and token validation flow.
6. How `FORMESH_MCP_TOKEN` is generated, stored, rotated, and loaded.
7. Whether token persistence survives container replacement/redeployment.
8. All currently exposed MCP tools, names, descriptions, input schemas, output schemas, annotations, and metadata.
9. Whether resources/prompts or additional MCP capabilities are exposed.
10. Whether tool calls can run for several minutes and how progress/cancellation work.
11. Whether inputs/results include large image, base64, binary, or structured content.
12. Existing remote error/result behavior and status codes.
13. Rate limits, concurrency limits, timeouts, and job idempotency behavior.
14. CORS is not the deciding factor for a direct server-to-server MCP client, but authentication, TLS, reverse proxy, and public endpoint routing must be verified.
15. Existing license and attribution requirements before reusing names, descriptions, or assets.

### Backend changes policy

The default is **no backend changes**. Only request a backend change if an audit or end-to-end test proves it is required for standards-compliant remote MCP access, secure authentication, tool/result fidelity, large payload support, progress/cancellation, or durable token storage.

Any required backend change must be separately scoped, explained, tested, and kept out of this new package repository unless the package itself is the correct owner.

## 16. Implementation Phases

### Phase 0 — Existing backend reconnaissance

- Inspect the existing ForMesh3D MCP implementation and deployment configuration.
- Capture the current tool catalog and schemas as sanitized fixtures.
- Verify endpoint transport, authentication, result shapes, payload sizes, timeouts, and session behavior.
- Record backend gaps and required changes, if any.

**Exit criteria:** A verified compatibility note exists; no important transport/auth/schema assumption remains unexamined.

### Phase 1 — New repository foundation

- Create the new repository and initial project metadata.
- Add `src/` package layout, `pyproject.toml`, `uv.lock`, `.gitignore`, license, README skeleton, and CI workflow.
- Select/pin the tested SDK 2.x API and Python version range.
- Add Ruff, Pyright, pytest, and pytest-asyncio configuration.

**Exit criteria:** Clean environment installs dependencies, checks run, and a minimal wheel builds.

### Phase 2 — Configuration and CLI

- Implement environment-based configuration.
- Validate endpoint and required token.
- Implement redaction-safe errors and stderr logging.
- Add `formesh3d-mcp` entry point and `python -m formesh3d_mcp` support.

**Exit criteria:** CLI starts with valid test config and fails safely with invalid/missing config.

### Phase 3 — Remote MCP client

- Create one managed Streamable HTTP MCP client.
- Configure bearer auth through the SDK-supported `httpx2.AsyncClient` integration.
- Implement initialization, connection lifecycle, timeouts, and cleanup.
- Verify authentication success/failure against the test remote server.

**Exit criteria:** Client can initialize and list remote tools from the test MCP server.

### Phase 4 — Dynamic local proxy

- Implement local low-level MCP `Server` handlers for `tools/list` and `tools/call`.
- Implement remote pagination and the in-memory tool registry.
- Preserve tool schema/metadata and full result types.
- Implement cache refresh and unknown-tool handling.
- Do not advertise unimplemented resources/prompts/capabilities.

**Exit criteria:** An MCP client connected over STDIO sees the test remote tools and can successfully call them without schema/result loss.

### Phase 5 — Reliability, security, and performance

- Add reconnect handling, safe error mapping, cancellation behavior, and graceful shutdown.
- Enforce no automatic replay of uncertain generation calls.
- Verify concurrency behavior and set a safe configurable bound.
- Benchmark direct remote calls versus proxied calls.
- Test large payloads and long-running tools with the actual backend limits.

**Exit criteria:** No credential leaks, no silent failures, no unsafe duplicate tool execution, and documented measured proxy overhead.

### Phase 6 — Client compatibility and documentation

- Verify setup with Cursor, Claude Code, VS Code, and generic STDIO configuration.
- Add exact host-specific examples using placeholder secrets.
- Write installation, configuration, troubleshooting, and developer documentation.

**Exit criteria:** A clean user environment can install/configure the package and discover/call ForMesh3D tools using supported clients.

### Phase 7 — Release readiness

- Run full cross-platform tests and package artifact checks.
- Confirm the PyPI name.
- Configure trusted publishing.
- Publish a versioned release and verify fresh `uvx` installation.
- Optionally publish an MCP Registry listing.

**Exit criteria:** Publicly installable package, verified release artifacts, working docs, and no unresolved release-blocking defects.

## 17. Definition of Done

The project is complete for v1 only when all of the following are true:

- [ ] Separate public GitHub repository exists.
- [ ] Python package builds as wheel and sdist.
- [ ] Package installs independently and does not need the ForMesh3D source repository.
- [ ] CLI command starts the local MCP server over STDIO.
- [ ] Package connects to the actual ForMesh3D remote `/mcp` endpoint over Streamable HTTP.
- [ ] Bearer token authentication works with the existing ForMesh3D token mechanism.
- [ ] No `P3D_API_KEY` is required or exposed locally.
- [ ] The package dynamically discovers all current remote tools.
- [ ] Tool names, schemas, and descriptions are preserved.
- [ ] Tool arguments are forwarded correctly.
- [ ] Text, structured, image, and other actually-used result content is preserved.
- [ ] Authentication, timeout, network, and remote tool errors are handled safely.
- [ ] Uncertain generation calls are not automatically replayed.
- [ ] stdout is protocol-only; diagnostics go to stderr.
- [ ] Shutdown and resource cleanup work.
- [ ] Unit, integration, STDIO, packaging, and cross-platform tests pass.
- [ ] Cursor, Claude Code, and VS Code setup examples are tested against their current configuration formats.
- [ ] README and troubleshooting docs are complete.
- [ ] `uvx` installation works from the published package.
- [ ] CI and release workflow are active.
- [ ] No credentials, generated artifacts, or local environment files are committed.

## 18. Explicit Non-Goals for V1

Do not add these unless a separate requirement is approved:

- Graphical desktop/web UI.
- Local 3D model execution, model downloads, CUDA, PyTorch, or GPU management.
- Duplicate ForMesh3D tool implementations.
- A custom AI agent or custom MCP client.
- New backend API endpoints without a proven requirement.
- A database, Redis, Celery, or local web service inside the package.
- Telemetry that collects user prompts, tool arguments, generated assets, or bearer tokens.
- Automatic retries of generation calls.
- Agent-specific business logic.

## 19. Risks and Open Questions

| Risk / question | Why it matters | Required action |
|---|---|---|
| Existing remote server SDK/protocol version | Local and remote implementations may differ in supported protocol fields. | Audit both sides and run interoperability tests. |
| Current `/mcp` endpoint behavior | Route name alone does not prove Streamable HTTP compatibility. | Verify initialize, list, call, session, and auth against the actual deployment. |
| Token durability | A server-side token stored in an ephemeral container filesystem may disappear on redeploy. | Verify persistent storage or request a backend fix. |
| Dynamic tool schema fidelity | Naive re-registration can alter required fields or JSON Schema. | Use low-level server handlers and schema/result fidelity tests. |
| Long-running generation | Default HTTP read limits may terminate valid operations. | Inspect actual tool durations and set a configurable read timeout. |
| Large image/result payloads | SDK HTTP/SSE size limits may reject or truncate content. | Measure real payloads and configure limits deliberately. |
| Ambiguous network failures | Replaying a generation call can create duplicate jobs. | Never auto-retry uncertain tool calls; add idempotency only with backend support. |
| Agent configuration differences | Cursor, Claude Code, and VS Code configuration formats can change. | Verify current official docs and test each example. |
| Package name availability | PyPI names are globally unique. | Confirm `formesh3d-mcp` availability before release. |
| License compatibility | New package distribution may need matching licensing/attribution. | Inspect existing repository license before copying content. |

## 20. Documentation and Reference Sources

The implementation agent must re-check these official sources before coding because SDK APIs and host configuration formats can change.

- [Official MCP Python SDK repository](https://github.com/modelcontextprotocol/python-sdk)
- [Official MCP Python SDK releases](https://github.com/modelcontextprotocol/python-sdk/releases)
- [Official Python SDK client transports](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/client/transports.md)
- [Official Python SDK low-level server guide](https://py.sdk.modelcontextprotocol.io/advanced/low-level-server/)
- [Official Python SDK migration guide](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/migration.md)
- [uv tools / `uvx` documentation](https://docs.astral.sh/uv/guides/tools/)
- [uv build backend documentation](https://docs.astral.sh/uv/concepts/build-backend/)
- [uv package build and publish guide](https://docs.astral.sh/uv/guides/package/)

### Verified technical notes at plan creation

- The official MCP Python SDK repository documents Python 3.11+ and supports both MCP client and server roles with STDIO and Streamable HTTP transports.
- The SDK release page currently identifies v2.3.0 as the latest release at the time this plan was researched.
- SDK v2 client documentation describes connecting to a URL over Streamable HTTP and supplying custom auth/timeout configuration through an `httpx2.AsyncClient`.
- SDK v2.3.0 release notes specify `httpx2>=2.10.0`, document `max_sse_event_size`, and note a default 1 MiB SSE event limit.
- The SDK v2.3.0 release notes describe a default 4 MiB request-body limit for Streamable HTTP servers; verify whether the existing ForMesh3D server needs a deliberate override for its actual tool inputs.
- uv documents `uvx` as an alias for `uv tool run`, which runs Python CLI tools in isolated environments.
- uv documents `uv_build` as a fast native build backend intended for most pure-Python projects.

**Important status distinction:** These are current upstream SDK/tooling facts. They do not prove anything about the current ForMesh3D repository, its actual tool schemas, its production URL, or its deployment persistence. Those items remain unverified until the new repository implementation starts with the mandatory backend audit.

---

**Implementation instruction:** Start with Phase 0. Do not begin coding the proxy until the existing ForMesh3D MCP endpoint, authentication, tool catalog, and actual protocol behavior have been inspected and recorded.

---

## User-approved implementation decisions (2026-12-08)

These decisions supersede conflicting implementation suggestions above for the v1 client/CLI experience, while preserving the original planning notes verbatim:

- Keep Python source modules directly under `src/`; do not create `src/formesh3d_mcp/`.
- Install from a root-level `install.sh`. The one-line unauthenticated `curl` installer is for the public release; no custom GitHub token/login flow is included. Keep repository visibility private until the owner publishes it.
- The interactive setup wizard accepts the remote MCP endpoint and personal bearer token, probes the MCP handshake and tool catalog, stores the endpoint in per-user config, and stores the token in the operating system keyring only. No plaintext fallback is allowed.
- Public CLI names are `fm3d` and `formesh3d`. Five management options: `--help`, `--version`, `--setup` (also used for reconfiguration), `--endpoint URL`, and `--token`. Running without a management option starts the STDIO bridge.
- Setup attempts a same-machine Nuitka standalone build and installs the compiled launcher aliases when a C compiler is available. The Python launcher remains the supported fallback if native compilation fails. No latency improvement claim is allowed without separate startup and end-to-end benchmarks.

---

## AI-agent-first setup plan (2026-12-09)

This section supersedes the "user-approved implementation decisions (2026-12-08)" bullets that say "keyring only", "no plaintext fallback", and "five management options". Those decisions were correct for the original human-only wizard; the tool is now agent-first.

### Goals

- An AI agent (OpenCode, Claude Code, Cursor, Antigravity, Windsurf, Gemini CLI, Claude Desktop) can install and configure the bridge from a single curl command without a human typing into a wizard.
- The setup wizard stays available for humans, but nothing agent-facing ever blocks on `input()`/`getpass()`.
- The human only supplies the personal token, by pasting it into the bridge's owner-only `.env` file. The agent never asks for the token in chat and never echoes it.
- Skills/slash-command markdown live in the repository root (`skills/`) and are copied into the selected agent's global skill/command directories during `--agent` setup.
- Every install prints the full command cheat sheet so an agent can immediately pick the right flags.

### Command surface

| Command | Behaviour |
|---|---|
| `fm3d --status` | JSON: `configured`, `endpoint`, `token_source` (`env`/`file`/`keyring`/`none`), `version`. Never prints the token. |
| `fm3d --setup --endpoint URL --token TOKEN --agent NAME` | Fully non-interactive: validate, probe, save, register the MCP client, install skills. |
| `fm3d --setup --endpoint URL --agent NAME` | Saves the endpoint, registers the client, prints where to paste `FORMESH_MCP_TOKEN` into `<config>/ .env`; no token prompt. |
| `fm3d --endpoint URL --token TOKEN` | Update endpoint+token without the wizard. |
| `fm3d --agent NAME` | Register an already-configured bridge in an MCP client config (merged, `.bak` kept). |
| `fm3d --install-skills [--agent NAME]` | Copy `skills/` into the agent's global skill/command directories. |
| `fm3d --update` / `--reinstall` / `--uninstall` | Lifecycle from the installed CLI. |
| `fm3d` | Start the STDIO bridge (agents' normal entry point). |

### Token/endpoint resolution order

1. Process environment (`FORMESH_MCP_URL`, `FORMESH_MCP_TOKEN`).
2. `<config dir>/.env` (owner-only, written by the human, never by the wizard).
3. OS keyring / `<config dir>/token` (written by the wizard).

### Agent config targets

| Agent | Config | Shape |
|---|---|---|
| `opencode` | `~/.config/opencode/opencode.json` | `mcp.formesh3d = {type: local, command: [fm3d], environment, enabled}` |
| `claude` (Claude Code) | `~/.claude.json` | `mcpServers.formesh3d = {command, args, env}` |
| `claude-desktop` | platform Claude config | `mcpServers.formesh3d` |
| `cursor` | `~/.cursor/mcp.json` | `mcpServers.formesh3d` |
| `antigravity` | `~/.gemini/config/mcp_config.json` | `mcpServers.formesh3d` |
| `windsurf` | `~/.codeium/windsurf/mcp_config.json` | `mcpServers.formesh3d` |
| `gemini` | `~/.gemini/settings.json` | `mcpServers.formesh3d` |

All writers merge into the existing JSON, keep a `.bak`, and write with owner-only permissions. None of them put the token in the client config; `fm3d` reads it from the environment/`.env`/keyring.

### Human-only steps

1. Agent runs the curl/installer or `bash install.sh --agent NAME`.
2. Agent runs `fm3d --setup --endpoint https://host/mcp --agent NAME`.
3. If `--status` reports `token_source: none`, the agent tells the human: "Paste `FORMESH_MCP_TOKEN=<token>` into `~/.config/formesh3d/.env`, then restart your MCP client."
4. Agent restarts the client and re-runs `fm3d --status`.

### Skills

- `skills/formesh3d/SKILL.md` documents the bridge tools and the non-interactive CLI.
- `skills/formesh3d/commands/*.md` contains slash-command templates (health, setup, rotate-token guidance).
- `install.sh` copies `skills/` to `<data dir>/skills` so the installed CLI can re-copy it; `fm3d --install-skills` copies from there into the selected agent's directories.
- A later `system-prompt.md` can live in the same folder and be pasted into any agent's system prompt.

### Acceptance checks

- `fm3d --status` valid JSON, no secret, exit 0 configured or not.
- `fm3d --setup --endpoint ... --agent opencode` in a non-TTY shell never blocks and exits 0.
- Agent config is valid JSON, existing keys preserved, `.bak` created, mode `0600`.
- `fm3d --setup` on a TTY still shows the banner and prompts as before.
- `--uninstall` removes config, `.env`, token, source checkout and launchers.

### Detailed specification (implementation contract)

#### 1. Credential storage

- `<config dir>` is `$XDG_CONFIG_HOME/formesh3d` on Linux, `~/Library/Application Support/formesh3d` on macOS, `%APPDATA%\formesh3d` on Windows, overridable with `FORMESH3D_CONFIG_DIR`.
- New file `<config dir>/.env` is human-edited, mode `0600`, KEY=VALUE lines, `#` comments. Recognised keys: `FORMESH_MCP_URL`, `FORMESH_MCP_TOKEN`.
- Resolution order for both values: process environment → `.env` → keyring/token file. The wizard never writes `.env`.
- `fm3d --status` reports only presence and source, never the secret.

#### 2. Non-interactive setup

- `fm3d --setup --endpoint URL --token TOKEN` validates both, probes the remote server, saves them, and exits 0 without reading stdin.
- `fm3d --setup --endpoint URL` (no token, non-TTY): validates and saves the endpoint, skips the probe, prints `Add FORESH_MCP_TOKEN=<token> to <config dir>/.env`, exits 0.
- Any interactive path (`--setup` with missing values, `--token` without a value) on a non-TTY must fail fast with exit 2 and an actionable message instead of blocking.
- `--setup` still clears the terminal and prints the banner on a TTY.

#### 3. Agent registration

- `--agent NAME` accepts `opencode`, `claude`, `claude-desktop`, `cursor`, `antigravity`, `windsurf`, `gemini`.
- Writers merge, never replace the whole file: existing unrelated servers/keys are preserved, a `.bak` copy is written first, the result is valid indented JSON with a trailing newline and mode `0600`.
- Server entry is always `formesh3d` executing `fm3d` with no token in the client config.
- `--agent` can be combined with `--setup`, `--endpoint`, `--token`; on completion the client is registered and a restart hint is printed.

#### 4. Skills and slash commands

- Repository root `skills/`:
  - `skills/formesh3d/SKILL.md` — agent-facing usage guide (status, setup, token via `.env`, tool list, troubleshooting).
  - `skills/formesh3d/commands/status.md`, `setup.md`, `rotate-token.md` — slash-command prompts.
- `install.sh` copies `skills/` to `<data dir>/skills` after installing.
- `fm3d --install-skills [--agent NAME]` copies from `<data dir>/skills` (fallback: the checkout's `skills/`) to:
  - `opencode`: `~/.config/opencode/skill/formesh3d/` and `~/.config/opencode/command/*.md`
  - `claude`: `~/.claude/skills/formesh3d/` and `~/.claude/commands/*.md`
  - other agents: `<config dir>/skills` plus a printed path, because their global skill layout is not stable.
- Copying is idempotent and never deletes user files.

#### 5. Installer output

- After a successful install, `install.sh` prints a command cheat sheet (status, setup with flags, agent registration, skills, update, reinstall, uninstall) so an agent can act without re-reading the README.
- Installer accepts `--agent NAME` and forwards it to the setup call; without a TTY it prints the exact non-interactive `fm3d --setup ... --agent NAME` command instead of launching the wizard.

#### 6. Error handling

- Unknown `--agent` value exits 2 and lists valid names.
- Invalid JSON in a target client config exits 2 with the file path; the original file is untouched.
- Failed probe exits 2 and saves nothing.
- Ctrl+C during interactive setup rolls back partial credentials and restores the terminal.
- `--uninstall` removes `.env`, token, config, data/source, skills copy and launchers.

#### 7. Tests

- Unit: `.env` resolution precedence; non-TTY setup without token saves endpoint only; unknown agent; merge preserves existing keys + `.bak`; skills copy idempotent; status JSON has no secret; prompt paths still work on TTY (pty check).
- Manual: install from checkout, run the agent one-liners for opencode and claude, verify JSON, restart hint, `--status` before/after token.
