from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import config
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
    monkeypatch.setattr(main, "_probe", lambda *_args: 3)
    monkeypatch.setattr(main, "write_token", saved.append)

    assert main.run_token(main.TerminalUI(), "n" * 48) == 0
    assert saved == ["n" * 48]


def test_management_flags_parse() -> None:
    parser = main._build_parser()

    assert parser.parse_args(["--setup"]).setup is True
    assert parser.parse_args(["--endpoint", "https://example.test/mcp"]).endpoint == (
        "https://example.test/mcp"
    )
    assert parser.parse_args(["--token"]).token == ""
    assert parser.parse_args(["--token", "t" * 48]).token == "t" * 48
    assert parser.parse_args(["--agent", "opencode"]).agent == "opencode"
    assert parser.parse_args(["--status"]).status is True


def test_removed_skill_installer_flag_is_not_advertised_or_accepted() -> None:
    parser = main._build_parser()
    assert "--install-skills" not in parser.format_help()

    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--install-skills", "--agent", "opencode"])

    assert exc.value.code == 2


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


def test_save_credentials_rolls_back_on_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tokens: list[str | None] = [None]
    deleted: list[bool] = []

    def fake_write(value: str) -> None:
        tokens[0] = value

    def interrupted(_endpoint: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(main, "read_token", lambda: tokens[0])
    monkeypatch.setattr(main, "write_token", fake_write)
    monkeypatch.setattr(main, "save_settings", interrupted)
    monkeypatch.setattr(config, "delete_token", lambda: deleted.append(True))

    with pytest.raises(KeyboardInterrupt):
        main._save_credentials("https://example.test/mcp", "t" * 40)

    assert deleted == [True]
    assert tokens[0] == "t" * 40  # written by us, then removed by the rollback


def test_update_fetches_and_rebuilds_a_managed_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    managed = tmp_path / "data" / "source"
    (managed / ".git").mkdir(parents=True)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(main, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(
        main,
        "_git",
        lambda *args: calls.append(args) or subprocess.CompletedProcess(args, 0, "", ""),
    )
    rebuilt: list[Path] = []
    monkeypatch.setattr(main, "_rebuild", lambda source, ui: rebuilt.append(source) or 0)

    assert main.run_update(main.TerminalUI()) == 0
    assert rebuilt == [managed]
    assert ("-C", str(managed), "fetch", "--depth", "1", "origin") in calls
    assert ("-C", str(managed), "checkout", "-q", "--detach", "FETCH_HEAD") in calls


def test_update_fast_forwards_a_user_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    checkout = tmp_path / "checkout"
    (checkout / ".git").mkdir(parents=True)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(main, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(main, "_installed_source", lambda: checkout)
    monkeypatch.setattr(
        main,
        "_git",
        lambda *args: calls.append(args) or subprocess.CompletedProcess(args, 0, "", ""),
    )
    monkeypatch.setattr(main, "_rebuild", lambda source, ui: 0)

    assert main.run_update(main.TerminalUI()) == 0
    assert calls == [("-C", str(checkout), "pull", "--ff-only")]


def test_update_requires_a_managed_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(main, "data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(main, "_installed_source", lambda: None)

    with pytest.raises(ConfigurationError, match="No git source checkout"):
        main.run_update(main.TerminalUI())


def test_uninstall_removes_settings_and_launchers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "config"
    data_path = tmp_path / "data"
    bin_dir = tmp_path / "bin"
    for path in (config_path, data_path, bin_dir):
        path.mkdir()
    (data_path / "source").mkdir()
    (bin_dir / "fm3d").write_text("launcher", encoding="utf-8")
    deleted: list[bool] = []

    monkeypatch.setattr(main, "config_dir", lambda: config_path)
    monkeypatch.setattr(main, "data_dir", lambda: data_path)
    monkeypatch.setattr(main, "_uv_tool_bin", lambda: bin_dir)
    monkeypatch.setattr(main, "delete_token", lambda: deleted.append(True))
    monkeypatch.setattr(main.shutil, "which", lambda name: None)

    assert main.run_uninstall(main.TerminalUI()) == 0
    assert deleted == [True]
    assert config_path.exists() is False
    assert data_path.exists() is False
    assert (bin_dir / "fm3d").exists() is False


def test_register_agent_merges_existing_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    path = tmp_path / "opencode.json"
    path.write_text('{"theme": "dark"}\n', encoding="utf-8")
    monkeypatch.setattr(main, "_agent_config", lambda name: (path, "opencode"))

    main.register_agent("opencode", main.TerminalUI())

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["theme"] == "dark"
    assert data["mcp"]["formesh3d"]["command"] == ["fm3d"]
    assert (tmp_path / "opencode.json.bak").is_file()


def test_status_prints_json_without_the_token(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FORMESH_MCP_URL", "https://example.test/mcp")
    monkeypatch.setenv("FORMESH_MCP_TOKEN", "t" * 48)

    assert main.run_status() == 0
    output = capsys.readouterr().out
    assert '"token_source": "env"' in output
    assert "t" * 48 not in output


def test_masked_input_falls_back_to_getpass_without_tty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(main.getpass, "getpass", lambda prompt: "secret")

    assert main._masked_input("Token: ") == "secret"


def test_probe_preserves_safe_remote_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_probe(_endpoint: str, _token: str) -> int:
        raise RemoteConnectionError("HTTP 404 from ForMesh3D")

    monkeypatch.setattr(main, "_probe_remote", fail_probe)

    with pytest.raises(ConfigurationError, match="HTTP 404 from ForMesh3D"):
        main._probe("https://example.test/mcp", "t" * 48, main.TerminalUI(), "Probing")
