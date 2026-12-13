# Contributing

Thanks for your interest in improving ForMesh3D MCP Bridge.

This project is a local protocol bridge. It discovers and forwards the live tool catalog exposed by a ForMesh3D server. Backend tool implementations, models, GPU scheduling, jobs, workspaces, and persistence belong to the remote server and should not be reimplemented here.

## Start here

Before making a change, read:

- [Architecture](docs/ARCHITECTURE.md) for the responsibility boundary and request lifecycle.
- [Configuration](docs/CONFIGURATION.md) for endpoint and credential behavior.
- [Security policy](SECURITY.md) before changing authentication, file transfer, or credential handling.

Keep pull requests focused. Avoid unrelated refactoring and preserve compatibility with the supported MCP SDK range in `pyproject.toml`.

## Development setup

Requirements:

- Python 3.11 or newer
- `uv`
- A C compiler only when testing the optional Nuitka native build

Clone the repository and install all development dependencies:

```bash
uv sync --all-groups --locked
```

Run the project checks:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

For focused tests:

```bash
uv run pytest tests/unit -v
uv run pytest tests/integration -v
```

Integration tests need a reachable ForMesh3D MCP endpoint and valid credentials through `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN`, or a completed local setup. They are skipped when the required configuration is unavailable.

## Project structure

```text
src/
├── app.py              # STDIO application lifecycle
├── config.py           # Validated settings and credentials
├── entry.py            # Nuitka native entry point
├── errors.py           # Bridge-safe error types
├── main.py             # CLI and setup wizard
├── proxy_server.py     # Local MCP server and tool forwarding
├── remote_client.py    # Authenticated Streamable HTTP client
├── system_prompt.py    # Agent-facing MCP instructions
├── tools.py            # Dynamic remote tool registry
└── version.py          # Package version
```

The source modules intentionally live directly under `src/`. The package is built as top-level Python modules using setuptools `py-modules`.

## Engineering guidelines

- Keep the remote ForMesh3D server authoritative for tool schemas and behavior.
- Preserve remote tool names, argument schemas, metadata, and structured results.
- Reject unsupported wire fields explicitly instead of silently dropping them.
- Keep STDOUT reserved for MCP protocol messages. Send diagnostics to STDERR.
- Preserve bounded concurrency and payload limits.
- Never replay a state-changing remote tool call after an ambiguous timeout or disconnect. The operation may already have been accepted.
- For file transfers, validate local paths, enforce route and origin checks, and preserve upload/download integrity guarantees.
- Never log credentials or include secrets in test fixtures.
- Keep public behavior and configuration documentation aligned with the implementation.

## Native build

The setup command may try to compile the bridge with Nuitka on the current machine. A compatible C compiler is required. If compilation is unavailable or fails, the Python launcher remains the supported fallback.

Do not claim that native compilation accelerates remote operations. It can reduce local startup and import overhead, but does not improve network latency, server queue time, or GPU execution time.

## Pull request checklist

Before submitting a pull request:

- [ ] Explain the problem and the behavior changed.
- [ ] Keep the diff limited to the intended scope.
- [ ] Add or update tests for behavior changes.
- [ ] Run the relevant checks and report their results.
- [ ] Update documentation when CLI options, configuration, or user-visible behavior changes.
- [ ] Review the diff for credentials, private endpoint details, generated files, and unrelated changes.

Do not include real bearer tokens, private endpoint credentials, local MCP client configuration, or generated environment files. The committed lockfile is part of dependency management and should only change when required.

## Reporting security issues

Do not report vulnerabilities in public issues. Follow the private reporting instructions in [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions will be licensed under the MIT License.
