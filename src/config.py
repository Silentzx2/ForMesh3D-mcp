"""Validated bridge settings and OS-keyring-backed local configuration."""

from __future__ import annotations

import ipaddress
import json
import math
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    """Raised when required bridge configuration is missing or unsafe."""


_APP_DIR = "formesh3d"
_KEYRING_SERVICE = "ForMesh3D MCP Bridge"
_KEYRING_USERNAME = "remote-bearer-token"
_KEYRING_MODULE_PREFIXES = (
    "keyring.backends.SecretService",
    "keyring.backends.kwallet",
    "keyring.backends.Windows",
    "keyring.backends.macOS",
)
# Align with ForMesh3D's 10 MiB download_asset cap: Base64 (~13.3 MiB) emitted in both
# text content and structuredContent totals ~27 MiB, which exceeds MCP SDK's 1 MiB SSE default.
_DEFAULT_MAX_RESULT_BYTES = 32 * 1024 * 1024


def _positive_float(name: str, default: float, *, maximum: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number") from exc
    if not math.isfinite(value) or value <= 0 or value > maximum:
        raise ConfigurationError(f"{name} must be greater than 0 and at most {maximum:g}")
    return value


def _positive_int(name: str, default: int, *, maximum: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
    if not 1 <= value <= maximum:
        raise ConfigurationError(f"{name} must be between 1 and {maximum}")
    return value


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate_endpoint(value: str) -> str:
    """Validate and normalize an absolute HTTP(S) Streamable HTTP endpoint."""
    value = value.strip()
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ConfigurationError("Endpoint is not a valid absolute URL") from exc

    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ConfigurationError("Endpoint must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigurationError("Endpoint must not contain credentials, query, or fragment")
    if parsed.path in {"", "/"}:
        raise ConfigurationError("Endpoint must include its MCP path, normally /mcp")
    if port is not None and not 1 <= port <= 65535:
        raise ConfigurationError("Endpoint contains an invalid port")
    if parsed.scheme == "http" and not _is_loopback(parsed.hostname):
        raise ConfigurationError("Plain HTTP is allowed only for localhost/loopback development")
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        raise ConfigurationError("Endpoint must not contain whitespace or control characters")
    return value.rstrip("/")


def validate_token(value: str) -> str:
    if (
        not value
        or len(value) < 32
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ConfigurationError(
            "Personal MCP token must be at least 32 characters with no spaces or control characters"
        )
    return value


def config_dir() -> Path:
    """Return the per-user configuration directory without creating it."""
    override = os.getenv("FORMESH3D_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        root = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config"))
    return root / _APP_DIR


def data_dir() -> Path:
    """Return the per-user application data directory."""
    if sys.platform == "win32":
        root = Path(os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / _APP_DIR


def config_file() -> Path:
    return config_dir() / "config.json"


def load_settings() -> dict[str, Any]:
    path = config_file()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(
            "Saved configuration is unreadable; run `fm3d --setup` again"
        ) from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ConfigurationError(
            "Saved configuration has an unsupported format; run `fm3d --setup`"
        )
    endpoint = data.get("endpoint")
    if not isinstance(endpoint, str):
        raise ConfigurationError(
            "Saved configuration has no valid endpoint; run `fm3d --setup`"
        )
    return {"endpoint": validate_endpoint(endpoint)}


def save_settings(endpoint: str) -> None:
    """Atomically persist non-secret settings with owner-only permissions."""
    safe_endpoint = validate_endpoint(endpoint)
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        directory.chmod(0o700)

    payload = json.dumps({"version": 1, "endpoint": safe_endpoint}, indent=2) + "\n"
    fd, temporary_name = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
    temporary_path = Path(temporary_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, config_file())
        if os.name != "nt":
            config_file().chmod(0o600)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _is_supported_keyring_backend(backend: Any) -> bool:
    module_name = type(backend).__module__
    if module_name.startswith(_KEYRING_MODULE_PREFIXES):
        return True
    if module_name != "keyring.backends.chainer":
        return False

    # Chainer is safe only when every selected backend is one of the supported OS stores.
    chained_backends = getattr(type(backend), "backends", ())
    return bool(chained_backends) and all(
        type(candidate).__module__.startswith(_KEYRING_MODULE_PREFIXES)
        for candidate in chained_backends
    )


def _system_keyring() -> Any:
    try:
        import keyring
    except ImportError as exc:
        raise ConfigurationError("OS keyring support is missing; reinstall ForMesh3D MCP") from exc

    backend = keyring.get_keyring()
    if not _is_supported_keyring_backend(backend):
        raise ConfigurationError(
            "No supported OS keyring is available. Unlock your system keyring (GNOME/KWallet, "
            "macOS Keychain, or Windows Credential Manager) and retry. "
            "No plaintext fallback is used."
        )
    return keyring


def read_token() -> str | None:
    try:
        value = _system_keyring().get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError("Could not read the token from the OS keyring") from exc
    return validate_token(value) if value else None


def write_token(value: str) -> None:
    token = validate_token(value)
    try:
        _system_keyring().set_password(_KEYRING_SERVICE, _KEYRING_USERNAME, token)
    except ConfigurationError:
        raise
    except Exception as exc:
        raise ConfigurationError("Could not save the token to the OS keyring") from exc


def delete_token() -> None:
    try:
        _system_keyring().delete_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
    except ConfigurationError:
        raise
    except Exception as exc:
        # A missing token is harmless during rollback; other keyring failures are not.
        if type(exc).__name__ not in {"PasswordDeleteError"}:
            raise ConfigurationError("Could not remove the token from the OS keyring") from exc


@dataclass(frozen=True, slots=True)
class BridgeConfig:
    """Runtime settings. The bearer token is never included in repr output."""

    remote_url: str
    token: str = field(repr=False)
    connect_timeout: float = 30.0
    read_timeout: float = 300.0
    tool_cache_ttl: float = 30.0
    max_concurrent_calls: int = 8
    max_argument_bytes: int = 4 * 1024 * 1024
    max_result_bytes: int = _DEFAULT_MAX_RESULT_BYTES
    max_sse_event_size: int = _DEFAULT_MAX_RESULT_BYTES
    log_level: str = "WARNING"

    @classmethod
    def from_env(cls) -> BridgeConfig:
        remote_url = os.getenv("FORMESH_MCP_URL", "").strip()
        if not remote_url:
            remote_url = load_settings().get("endpoint", "")
        token = os.getenv("FORMESH_MCP_TOKEN") or read_token() or ""
        if not remote_url:
            raise ConfigurationError("No endpoint configured; run `fm3d --setup`")
        if not token:
            raise ConfigurationError("No personal MCP token configured; run `fm3d --setup`")

        log_level = os.getenv("FORMESH_MCP_LOG_LEVEL", "WARNING").strip().upper() or "WARNING"
        if log_level not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ConfigurationError(
                "FORMESH_MCP_LOG_LEVEL must be CRITICAL, ERROR, WARNING, INFO, or DEBUG"
            )

        max_result_bytes = _positive_int(
            "FORMESH_MCP_MAX_RESULT_BYTES",
            _DEFAULT_MAX_RESULT_BYTES,
            maximum=128 * 1024 * 1024,
        )
        max_sse_event_size = _positive_int(
            "FORMESH_MCP_MAX_SSE_EVENT_SIZE",
            max_result_bytes,
            maximum=128 * 1024 * 1024,
        )

        return cls(
            remote_url=validate_endpoint(remote_url),
            token=validate_token(token),
            connect_timeout=_positive_float("FORMESH_MCP_CONNECT_TIMEOUT", 30.0, maximum=300.0),
            read_timeout=_positive_float("FORMESH_MCP_READ_TIMEOUT", 300.0, maximum=3600.0),
            tool_cache_ttl=_positive_float("FORMESH_MCP_TOOL_CACHE_TTL", 30.0, maximum=3600.0),
            max_concurrent_calls=_positive_int("FORMESH_MCP_MAX_CONCURRENT_CALLS", 8, maximum=128),
            max_argument_bytes=_positive_int(
                "FORMESH_MCP_MAX_ARGUMENT_BYTES", 4 * 1024 * 1024, maximum=64 * 1024 * 1024
            ),
            max_result_bytes=max_result_bytes,
            max_sse_event_size=max_sse_event_size,
            log_level=log_level,
        )
