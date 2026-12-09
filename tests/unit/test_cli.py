from __future__ import annotations

from pathlib import Path

import pytest

import main
from config import ConfigurationError
from errors import RemoteConnectionError


def test_help_is_available_without_bridge_configuration() -> None:
    with pytest.raises(SystemExit) as exc:
        main.main(["--help"])

    assert exc.value.code == 0


def test_version_is_available_without_bridge_configuration() -> None:
    with pytest.raises(SystemExit) as exc:
        main.main(["--version"])

    assert exc.value.code == 0


def test_endpoint_change_probes_before_persisting(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[str] = []
    monkeypatch.setattr(main, "_token_from_settings", lambda: "t" * 48)
    monkeypatch.setattr(main, "_probe", lambda *_args: 19)
    monkeypatch.setattr(main, "save_settings", saved.append)

    assert main.run_endpoint("https://new.example/mcp", main.TerminalUI()) == 0
    assert saved == ["https://new.example/mcp"]


def test_token_change_probes_before_saving(monkeypatch: pytest.MonkeyPatch) -> None:
    saved: list[str] = []
    monkeypatch.setattr(main, "_endpoint_from_settings", lambda: "https://example.test/mcp")
    monkeypatch.setattr(main, "_ask_token", lambda: "n" * 48)
    monkeypatch.setattr(main, "_probe", lambda *_args: 3)
    monkeypatch.setattr(main, "write_token", saved.append)

    assert main.run_token(main.TerminalUI()) == 0
    assert saved == ["n" * 48]


def test_management_flags_parse() -> None:
    parser = main._build_parser()

    assert parser.parse_args(["--setup"]).setup is True
    assert parser.parse_args(["--endpoint", "https://example.test/mcp"]).endpoint == (
        "https://example.test/mcp"
    )
    assert parser.parse_args(["--token"]).token is True


def test_legacy_subcommands_are_not_accepted() -> None:
    with pytest.raises(SystemExit) as exc:
        main.main(["setup"])

    assert exc.value.code == 2


def test_nuitka_command_includes_secretstorage_only_on_linux(tmp_path: Path) -> None:
    source = tmp_path / "entry.py"

    linux_cmd = main._nuitka_command(tmp_path, source, platform="linux")
    darwin_cmd = main._nuitka_command(tmp_path, source, platform="darwin")

    assert "--include-package=secretstorage" in linux_cmd
    assert "--include-distribution-metadata=secretstorage" in linux_cmd
    assert "--include-package=secretstorage" not in darwin_cmd
    assert "--include-distribution-metadata=secretstorage" not in darwin_cmd


def test_is_owned_launcher_recognizes_existing_native_binary(tmp_path: Path) -> None:
    native_root = tmp_path / "share" / "formesh3d"
    binary = native_root / "native" / "fm3d"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"\x7fELFbinary")

    link = tmp_path / "bin" / "fm3d"
    link.parent.mkdir(parents=True)
    link.symlink_to(binary)

    other = tmp_path / "bin" / "unrelated"
    other.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")

    assert main._is_owned_launcher(link, native_root) is True
    assert main._is_owned_launcher(other, native_root) is False


def test_probe_preserves_safe_remote_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_probe(_endpoint: str, _token: str) -> int:
        raise RemoteConnectionError("HTTP 404 from ForMesh3D")

    monkeypatch.setattr(main, "_probe_remote", fail_probe)

    with pytest.raises(ConfigurationError, match="HTTP 404 from ForMesh3D"):
        main._probe("https://example.test/mcp", "t" * 48, main.TerminalUI(), "Probing")
