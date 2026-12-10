# Contributing to ForMesh3D MCP Bridge

Thank you for considering a contribution. This repository is a **protocol bridge only** — it forwards the live remote ForMesh3D MCP tool catalog and calls. It does not reimplement backend domain logic, models, GPU scheduling, or persistence.

## Before changing code

1. Read [architecture](docs/ARCHITECTURE.md) and [configuration](docs/CONFIGURATION.md) to understand the responsibility boundary.
2. Inspect the official MCP SDK version (`mcp>=2.3.0,<3`) and relevant API before changing protocol integration.
3. Keep changes minimal and avoid reimplementing remote tools.
4. Preserve tool schema and result fidelity. Fail explicitly when the local SDK cannot represent a remote field.
5. Never replay a `tools/call` after an ambiguous failure (timeout/disconnect) — the remote operation may already have been accepted.

## Development environment

```bash
# Requires Python 3.11+ and uv
uv sync --all-groups --locked

# Run full check suite (what CI runs)
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

### Project structure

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

All Python modules are directly under `src/` — there is intentionally no nested `src/formesh3d_mcp/` package directory. The distribution uses setuptools `py-modules` so this flat import layout is included in wheels correctly.

## Native build

The interactive `fm3d --setup` command tries to compile `src/entry.py` as a Nuitka standalone executable on the current host. The public install script installs Nuitka 4.x as a build-time tool, not a runtime import. A same-machine C compiler is required. The standalone build explicitly includes Keyring backend modules and runtime distribution metadata for its dynamically discovered OS keyring providers (with `secretstorage` bundled only on Linux). If native compilation fails, the installed Python command remains available.

Do not claim that compilation always succeeds or that it speeds up remote operations — it only reduces local Python startup/import overhead.

## Testing

```bash
# Unit tests (no remote server needed)
uv run pytest tests/unit -v

# Integration tests (require configured remote endpoint)
uv run pytest tests/integration -v

# All tests
uv run pytest
```

Integration tests require a valid `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN` environment or a completed `fm3d --setup`. They are skipped automatically when credentials are not configured.

### Test conventions

- Mock the remote MCP client for unit tests; do not spin up a real server.
- Use the existing `RemoteMCPClient` and `RemoteToolRegistry` mocks in `tests/unit/conftest.py`.
- When adding a tool to the system prompt, update `tests/unit/test_proxy_server.py` to verify the prompt includes the new tool's guidance.

## Pull requests

Include:
- What behavior changed and why
- Tests run (unit, integration, or both)
- Protocol compatibility impact (MCP SDK version, schema forwarding)
- Any known limitations

Do **not** include:
- Real bearer tokens, remote endpoint secrets, private client config files
- Generated environment files (`.env`, `uv.lock` is committed but reviewed)

## Code style

- Ruff for linting and formatting (config in `pyproject.toml`)
- Pyright for static type checking (strict mode)
- Type hints required on all public functions
- Async functions use `async def` throughout; no `sync` wrappers

## Security

- Never log or print bearer tokens, endpoint URLs with credentials, or user keyring contents.
- Report vulnerabilities privately via GitHub Security Advisories.
- See [SECURITY.md](SECURITY.md) for the full policy.

## License

By contributing, you agree that your contributions will be licensed under the MIT License.