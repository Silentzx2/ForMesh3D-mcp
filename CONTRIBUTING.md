# Contributing

Keep this repository a protocol bridge. The ForMesh3D remote MCP server owns all domain tools and business behavior.

## Before changing code

1. Read `docs/TASKS.md` and `docs/architecture.md`.
2. Inspect the official MCP SDK version and relevant API before changing protocol integration.
3. Keep changes minimal and avoid reimplementing remote tools.
4. Preserve tool schema and result fidelity. Fail explicitly when the local SDK cannot represent a remote field.
5. Never replay a `tools/call` after an ambiguous failure.

## Development

```bash
uv sync --locked
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv build --no-sources
```

## Pull requests

Include the behavior changed, tests run, protocol compatibility impact, and any known limitations. Do not include real bearer tokens, remote endpoint secrets, private client config files or generated environment files.
