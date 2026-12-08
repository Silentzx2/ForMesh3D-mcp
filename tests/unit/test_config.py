from __future__ import annotations

import pytest

from formesh3d_mcp.config import BridgeConfig, ConfigurationError


@pytest.fixture(autouse=True)
def clean_config(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "FORMESH_MCP_URL",
        "FORMESH_MCP_TOKEN",
        "FORMESH_MCP_CONNECT_TIMEOUT",
        "FORMESH_MCP_READ_TIMEOUT",
        "FORMESH_MCP_TOOL_CACHE_TTL",
        "FORMESH_MCP_MAX_CONCURRENT_CALLS",
        "FORMESH_MCP_MAX_ARGUMENT_BYTES",
        "FORMESH_MCP_MAX_RESULT_BYTES",
        "FORMESH_MCP_LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)


def configure(monkeypatch: pytest.MonkeyPatch, url: str = "https://example.test/mcp") -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", url)
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "x" * 48)


def test_valid_configuration_uses_bounded_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    config = BridgeConfig.from_env()
    assert config.remote_url == "https://example.test/mcp"
    assert config.read_timeout == 300.0
    assert config.tool_cache_ttl == 30.0
    assert config.max_concurrent_calls == 8
    assert "x" * 48 not in repr(config)


def test_missing_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "x" * 48)
    with pytest.raises(ConfigurationError, match="FORMESH_MCP_URL is required"):
        BridgeConfig.from_env()


def test_short_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", "https://example.test/mcp")
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "too-short")
    with pytest.raises(ConfigurationError, match="at least 32 characters"):
        BridgeConfig.from_env()


@pytest.mark.parametrize(
    "url",
    [
        "http://example.test/mcp",
        "https://user:password@example.test/mcp",
        "https://example.test/mcp?token=secret",
        "https://example.test/",
        "ftp://example.test/mcp",
    ],
)
def test_unsafe_endpoint_urls_are_rejected(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    configure(monkeypatch, url)
    with pytest.raises(ConfigurationError):
        BridgeConfig.from_env()


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_loopback_http_is_allowed(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    configure(monkeypatch, f"http://{host}:8765/mcp")
    assert BridgeConfig.from_env().remote_url == f"http://{host}:8765/mcp"


def test_non_finite_timeout_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("FORMESH_MCP_READ_TIMEOUT", "nan")
    with pytest.raises(ConfigurationError, match="greater than 0"):
        BridgeConfig.from_env()


def test_timeout_and_concurrency_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("FORMESH_MCP_READ_TIMEOUT", "420")
    monkeypatch.setenv("FORMESH_MCP_MAX_CONCURRENT_CALLS", "12")
    config = BridgeConfig.from_env()
    assert config.read_timeout == 420.0
    assert config.max_concurrent_calls == 12


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("FORMESH_MCP_LOG_LEVEL", "TRACE")
    with pytest.raises(ConfigurationError, match="FORMESH_MCP_LOG_LEVEL"):
        BridgeConfig.from_env()
