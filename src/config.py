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
# Keep headroom for the 5 MiB Base64 thumbnail result and its MCP response envelope.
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


def env_file() -> Path:
    """Credential file; single source of truth for endpoint and token."""
    return config_dir() / ".env"


def stored_env(name: str) -> str:
    """Read NAME from the config .env file, without the process environment."""
    try:
        lines = env_file().read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return ""


def _env(name: str) -> str:
    return os.getenv(name) or stored_env(name)


def save_env(endpoint: str | None = None, token: str | None = None) -> None:
    """Atomically write endpoint and/or token to .env file."""
    path = env_file()
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        directory.chmod(0o700)

    # Read existing content
    existing: dict[str, str] = {}
    if path.exists():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            for line in lines:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                existing[key.strip()] = value.strip().strip('"').strip("'")
        except OSError:
            pass

    if endpoint is not None:
        existing["FORMESH_MCP_URL"] = validate_endpoint(endpoint)
    if token is not None:
        existing["FORMESH_MCP_TOKEN"] = validate_token(token)

    # Write atomically
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            for key in ("FORMESH_MCP_URL", "FORMESH_MCP_TOKEN"):
                if key in existing:
                    stream.write(f"{key}={existing[key]}\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
        if os.name != "nt":
            path.chmod(0o600)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def load_settings() -> dict[str, Any]:
    """Load settings from .env file (single source of truth)."""
    endpoint = stored_env("FORMESH_MCP_URL")
    if not endpoint:
        return {}
    return {"endpoint": validate_endpoint(endpoint)}


def save_settings(endpoint: str) -> None:
    """Atomically persist endpoint to .env file."""
    save_env(endpoint=endpoint)


def _write_private_file(path: Path, payload: str) -> None:
    """Atomically write a file only the owner can read."""
    directory = path.parent
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        directory.chmod(0o700)

    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=directory)
    temporary_path = Path(temporary_name)
    try:
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
        if os.name != "nt":
            path.chmod(0o600)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def token_file() -> Path:
    """Legacy token file path (deprecated; .env is now the single source of truth)."""
    return config_dir() / "token"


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


def _system_keyring() -> Any | None:
    try:
        import keyring
    except ImportError:
        return None

    backend = keyring.get_keyring()
    return keyring if _is_supported_keyring_backend(backend) else None


def keyring_available() -> bool:
    """True when a supported OS keyring back-end is present."""
    return _system_keyring() is not None


def read_token() -> str | None:
    keyring = _system_keyring()
    if keyring is not None:
        try:
            value = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
            if value:
                return validate_token(value)
        except Exception:
            # Backend exists but the service is unreachable/locked: use the token file instead.
            pass
    return _read_token_file()


def _read_token_file() -> str | None:
    try:
        value = token_file().read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ConfigurationError("Could not read the saved token file") from exc
    return validate_token(value) if value else None


def write_token(value: str) -> None:
    token = validate_token(value)
    keyring = _system_keyring()
    if keyring is not None:
        try:
            keyring.set_password(_KEYRING_SERVICE, _KEYRING_USERNAME, token)
            return
        except Exception:
            # Unreachable/locked keyring: fall through to the owner-only token file.
            pass
    try:
        _write_private_file(token_file(), token + "\n")
    except OSError as exc:
        raise ConfigurationError("Could not save the token to the config directory") from exc


def delete_token() -> None:
    token_file().unlink(missing_ok=True)
    keyring = _system_keyring()
    if keyring is None:
        return
    try:
        keyring.delete_password(_KEYRING_SERVICE, _KEYRING_USERNAME)
    except Exception:
        # A missing entry or an unreachable keyring is harmless during rotation/rollback.
        pass


@dataclass(frozen=True, slots=True)
class BridgeConfig:
    """Runtime settings. The bearer token is never included in repr output."""

    remote_url: str
    token: str = field(repr=False)
    connect_timeout: float = 30.0
    read_timeout: float = 300.0
    upload_timeout_seconds: float = 1800.0
    tool_cache_ttl: float = 30.0
    max_concurrent_calls: int = 8
    max_argument_bytes: int = 4 * 1024 * 1024
    max_result_bytes: int = _DEFAULT_MAX_RESULT_BYTES
    max_sse_event_size: int = _DEFAULT_MAX_RESULT_BYTES
    log_level: str = "WARNING"

    @classmethod
    def from_env(cls) -> BridgeConfig:
        remote_url = _env("FORMESH_MCP_URL").strip()
        if not remote_url:
            remote_url = load_settings().get("endpoint", "")
        token = _env("FORMESH_MCP_TOKEN") or read_token() or ""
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
            upload_timeout_seconds=_positive_float(
                "FORMESH_MCP_UPLOAD_TIMEOUT", 1800.0, maximum=7200.0
            ),
            tool_cache_ttl=_positive_float("FORMESH_MCP_TOOL_CACHE_TTL", 30.0, maximum=3600.0),
            max_concurrent_calls=_positive_int("FORMESH_MCP_MAX_CONCURRENT_CALLS", 8, maximum=128),
            max_argument_bytes=_positive_int(
                "FORMESH_MCP_MAX_ARGUMENT_BYTES", 4 * 1024 * 1024, maximum=64 * 1024 * 1024
            ),
            max_result_bytes=max_result_bytes,
            max_sse_event_size=max_sse_event_size,
            log_level=log_level,
        )
