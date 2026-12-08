"""Command-line entry point. Protocol output is owned exclusively by the MCP SDK."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from formesh3d_mcp import __version__
from formesh3d_mcp.app import run_stdio
from formesh3d_mcp.config import BridgeConfig, ConfigurationError


def _configure_logging(level: str = "WARNING") -> None:
    logging.basicConfig(
        level=getattr(logging, level),
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="formesh3d-mcp",
        description="Local STDIO bridge to a remote ForMesh3D MCP server.",
    )
    parser.add_argument("--version", action="version", version=f"formesh3d-mcp {__version__}")
    parser.parse_args(argv)

    try:
        config = BridgeConfig.from_env()
    except ConfigurationError as exc:
        _configure_logging("ERROR")
        logging.getLogger(__name__).error("Configuration error: %s", exc)
        return 2

    _configure_logging(config.log_level)
    try:
        asyncio.run(run_stdio(config))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # Exception messages can expose endpoint details or request metadata.
        logging.getLogger(__name__).error("Bridge stopped unexpectedly (%s)", type(exc).__name__)
        return 1
    return 0
