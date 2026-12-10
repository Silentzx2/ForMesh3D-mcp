from __future__ import annotations

from pathlib import Path

import pytest

import config
from config import (
    BridgeConfig,
    ConfigurationError,
    load_settings,
    read_token,
    save_settings,
    write_token,
)


@pytest.fixture(autouse=True)
def clean_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in (
        "FORMESH_MCP_URL",
        "FORMESH_MCP_TOKEN",
        "FORMESH_MCP_CONNECT_TIMEOUT",
        "FORMESH_MCP_READ_TIMEOUT",
        "FORMESH_MCP_TOOL_CACHE_TTL",
        "FORMESH_MCP_MAX_CONCURRENT_CALLS",
        "FORMESH_MCP_MAX_ARGUMENT_BYTES",
        "FORMESH_MCP_MAX_RESULT_BYTES",
        "FORMESH_MCP_MAX_SSE_EVENT_SIZE",
        "FORMESH_MCP_LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FORMESH3D_CONFIG_DIR", str(tmp_path / "config"))


def configure(monkeypatch: pytest.MonkeyPatch, url: str = "https://example.test/mcp") -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", url)
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "x" * 48)


def test_valid_configuration_uses_bounded_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)

    cfg = BridgeConfig.from_env()

    assert cfg.remote_url == "https://example.test/mcp"
    assert cfg.read_timeout == 300.0
    assert cfg.tool_cache_ttl == 30.0
    assert cfg.max_concurrent_calls == 8
    assert cfg.max_argument_bytes == 4 * 1024 * 1024
    assert cfg.max_result_bytes == 32 * 1024 * 1024
    assert cfg.max_sse_event_size == 32 * 1024 * 1024
    assert "x" * 48 not in repr(cfg)


def test_missing_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "x" * 48)

    with pytest.raises(ConfigurationError, match="No endpoint configured"):
        BridgeConfig.from_env()


def test_short_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", "https://example.test/mcp")
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "too-short")

    with pytest.raises(ConfigurationError, match="at least 32 characters"):
        BridgeConfig.from_env()


@pytest.mark.parametrize("bad_token", ["x" * 20 + "\r\n" + "y" * 20, "x" * 31 + "\x00"])
def test_control_characters_in_token_are_rejected(
    monkeypatch: pytest.MonkeyPatch, bad_token: str
) -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", "https://example.test/mcp")
    monkeypatch.setenv("FORMESH_MCP_TOKEN", bad_token)

    with pytest.raises(ConfigurationError, match="control characters"):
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


def test_timeout_concurrency_and_sse_limit_can_be_overridden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("FORMESH_MCP_READ_TIMEOUT", "420")
    monkeypatch.setenv("FORMESH_MCP_MAX_CONCURRENT_CALLS", "12")
    monkeypatch.setenv("FORMESH_MCP_MAX_RESULT_BYTES", str(40 * 1024 * 1024))
    monkeypatch.setenv("FORMESH_MCP_MAX_SSE_EVENT_SIZE", str(48 * 1024 * 1024))

    cfg = BridgeConfig.from_env()

    assert cfg.read_timeout == 420.0
    assert cfg.max_concurrent_calls == 12
    assert cfg.max_result_bytes == 40 * 1024 * 1024
    assert cfg.max_sse_event_size == 48 * 1024 * 1024


def test_env_endpoint_override_ignores_corrupt_local_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config.config_dir().mkdir(parents=True, exist_ok=True)
    config.config_file().write_text("{corrupt json", encoding="utf-8")
    configure(monkeypatch, "https://env-override.example/mcp")

    cfg = BridgeConfig.from_env()

    assert cfg.remote_url == "https://env-override.example/mcp"


def test_invalid_log_level_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    configure(monkeypatch)
    monkeypatch.setenv("FORMESH_MCP_LOG_LEVEL", "TRACE")

    with pytest.raises(ConfigurationError, match="FORMESH_MCP_LOG_LEVEL"):
        BridgeConfig.from_env()


def test_settings_are_atomic_owner_only_and_exclude_token(tmp_path: Path) -> None:
    save_settings("https://example.test/mcp")

    settings_path = config.config_file()
    assert load_settings() == {"endpoint": "https://example.test/mcp"}
    assert "token" not in settings_path.read_text(encoding="utf-8").lower()
    assert settings_path.stat().st_mode & 0o777 == 0o600
    assert list(settings_path.parent.glob("*.tmp")) == []


def test_token_uses_keyring_adapter_and_is_never_in_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeKeyring:
        value: str | None = None

        def get_password(self, service: str, username: str) -> str | None:
            assert service == "ForMesh3D MCP Bridge"
            assert username == "remote-bearer-token"
            return self.value

        def set_password(self, service: str, username: str, value: str) -> None:
            self.value = value

    fake_keyring = FakeKeyring()
    monkeypatch.setattr(config, "_system_keyring", lambda: fake_keyring)
    write_token("s" * 48)
    save_settings("https://example.test/mcp")

    assert read_token() == "s" * 48
    assert "s" * 48 not in config.config_file().read_text(encoding="utf-8")


def test_missing_keyring_stores_token_in_owner_only_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "_system_keyring", lambda: None)

    assert config.keyring_available() is False
    assert read_token() is None
    write_token("s" * 48)
    save_settings("https://example.test/mcp")

    assert read_token() == "s" * 48
    assert config.token_file().stat().st_mode & 0o777 == 0o600
    assert "s" * 48 not in config.config_file().read_text(encoding="utf-8")

    config.delete_token()
    assert read_token() is None


def test_broken_keyring_service_falls_back_to_token_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenKeyring:
        def get_password(self, service: str, username: str) -> str:
            raise RuntimeError("secret service unreachable")

        def set_password(self, service: str, username: str, value: str) -> None:
            raise RuntimeError("secret service unreachable")

        def delete_password(self, service: str, username: str) -> None:
            raise RuntimeError("secret service unreachable")

    monkeypatch.setattr(config, "_system_keyring", lambda: BrokenKeyring())

    assert read_token() is None
    write_token("s" * 48)
    assert read_token() == "s" * 48
    assert config.token_file().stat().st_mode & 0o777 == 0o600
    config.delete_token()
    assert config.token_file().exists() is False


def test_saved_settings_and_keyring_are_used_without_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeKeyring:
        def get_password(self, _service: str, _username: str) -> str:
            return "k" * 48

    monkeypatch.setattr(config, "_system_keyring", lambda: FakeKeyring())
    save_settings("https://saved.example/mcp")

    bridge_config = BridgeConfig.from_env()

    assert bridge_config.remote_url == "https://saved.example/mcp"
    assert bridge_config.token == "k" * 48


def test_chainer_backend_is_allowed_only_for_supported_os_stores() -> None:
    class SecretServiceBackend:
        __module__ = "keyring.backends.SecretService"

    class KWalletBackend:
        __module__ = "keyring.backends.kwallet"

    class PlaintextBackend:
        __module__ = "keyrings.alt.file"

    class ChainerBackend:
        __module__ = "keyring.backends.chainer"
        backends: list[object] = [SecretServiceBackend(), KWalletBackend()]

    assert config._is_supported_keyring_backend(ChainerBackend()) is True
    ChainerBackend.backends = [SecretServiceBackend(), PlaintextBackend()]
    assert config._is_supported_keyring_backend(ChainerBackend()) is False
