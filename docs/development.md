# Development

## Environment

Use Python 3.11 or newer and `uv`:

```bash
uv sync --all-groups
```

## Checks

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

## Structure

All application modules are top-level modules directly under `src/`. Do not introduce a nested `src/formesh3d_mcp/` directory. The distribution uses setuptools `py-modules` so that this flat import layout is included in wheels correctly.

## Native build

The interactive `fm3d --setup` command tries to compile `src/entry.py` as a Nuitka standalone executable on the current host. The public install script installs Nuitka 4.x as a build-time tool, not a runtime import. A same-machine C compiler is required. The standalone build explicitly includes Keyring backend modules and runtime distribution metadata for its dynamically discovered OS keyring providers (with `secretstorage` bundled only on Linux). If native compilation fails, the installed Python command remains available.

Do not claim that compilation accelerates remote tool execution. Benchmark CLI startup separately from remote network, queue and GPU durations. Compiler or linker errors must remain visible as a setup warning while preserving the Python fallback.

## Release

No PyPI release workflow is enabled by default. Before publishing, verify distribution-name ownership, create a protected release tag and configure PyPI Trusted Publishing (OIDC). Test a clean install from the wheel and the public GitHub installer before release.
