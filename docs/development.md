# Development

## Requirements

- Python 3.11 or newer
- uv
- Git

No CUDA, PyTorch, model checkpoints, Redis or ForMesh3D source checkout is needed.

## Setup

    uv sync --locked --all-groups

## Checks

    uv run pytest
    uv run ruff check .
    uv run ruff format --check .
    uv run pyright
    uv build --no-sources

The CI workflow resolves and validates uv.lock before the Python-version test matrix. On branch pushes it commits a newly resolved lockfile back to the pushed branch; pull requests use the lock artifact without writing to the PR branch.

## Design rules

- Keep the bridge generic; do not duplicate domain tools or hardcode ForMesh3D tool names.
- Preserve remote schemas/results as protocol models.
- Reject unknown fields that cannot be represented by the installed SDK.
- Keep STDOUT protocol-only and write diagnostics to STDERR.
- Never automatically replay an uncertain tools/call.
- Keep network timeouts, payload sizes, pagination and concurrency bounded.
