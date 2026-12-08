"""Validated, environment-only bridge configuration."""

from __future__ import annotations

import ipaddress
import math
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit


class ConfigurationError(ValueError):
    """Raised when required bridge configuration is missing or unsafe."""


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


def _validate_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ConfigurationError("FORMESH_MCP_URL is not a valid absolute URL") from exc

    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ConfigurationError("FORMESH_MCP_URL must be an absolute HTTP(S) URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigurationError("FORMESH_MCP_URL must not contain credentials, query, or fragment")
    if parsed.path in {"", "/"}:
        raise ConfigurationError(
            "FORMESH_MCP_URL must include the remote MCP endpoint path, normally /mcp"
        )
    if port is not None and not 1 <= port <= 65535:
        raise ConfigurationError("FORMESH_MCP_URL contains an invalid port")
    if parsed.scheme == "http" and not _is_loopback(parsed.hostname):
        raise ConfigurationError(
            "Plain HTTP is allowed only for localhost/loopback development URLs"
        )
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        raise ConfigurationError(
            "FORMESH_MCP_URL must not contain whitespace or control characters"
        )
    return value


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
    max_result_bytes: int = 20 * 1024 * 1024
    log_level: str = "WARNING"

    @classmethod
    def from_env(cls) -> BridgeConfig:
        remote_url = os.getenv("FORMESH_MCP_URL", "").strip()
        token = os.getenv("FORMESH_MCP_TOKEN", "")
        if not remote_url:
            raise ConfigurationError("FORMESH_MCP_URL is required")
        if not token or len(token) < 32 or any(char.isspace() for char in token):
            raise ConfigurationError(
                "FORMESH_MCP_TOKEN must be a non-empty token of at least 32 characters"
            )

        log_level = os.getenv("FORMESH_MCP_LOG_LEVEL", "WARNING").strip().upper() or "WARNING"
        if log_level not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ConfigurationError(
                "FORMESH_MCP_LOG_LEVEL must be CRITICAL, ERROR, WARNING, INFO, or DEBUG"
            )

        return cls(
            remote_url=_validate_url(remote_url),
            token=token,
            connect_timeout=_positive_float("FORMESH_MCP_CONNECT_TIMEOUT", 30.0, maximum=300.0),
            read_timeout=_positive_float("FORMESH_MCP_READ_TIMEOUT", 300.0, maximum=3600.0),
            tool_cache_ttl=_positive_float("FORMESH_MCP_TOOL_CACHE_TTL", 30.0, maximum=3600.0),
            max_concurrent_calls=_positive_int("FORMESH_MCP_MAX_CONCURRENT_CALLS", 8, maximum=128),
            max_argument_bytes=_positive_int(
                "FORMESH_MCP_MAX_ARGUMENT_BYTES", 4 * 1024 * 1024, maximum=64 * 1024 * 1024
            ),
            max_result_bytes=_positive_int(
                "FORMESH_MCP_MAX_RESULT_BYTES", 20 * 1024 * 1024, maximum=128 * 1024 * 1024
            ),
            log_level=log_level,
        )
