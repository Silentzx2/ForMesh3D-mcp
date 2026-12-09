"""ForMesh3D MCP command line and interactive first-run setup."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.util
import json
import logging
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Awaitable, Sequence
from pathlib import Path
from typing import TypeVar

from config import (
    BridgeConfig,
    ConfigurationError,
    config_dir,
    data_dir,
    delete_token,
    env_file,
    keyring_available,
    load_settings,
    read_token,
    save_settings,
    stored_env,
    validate_endpoint,
    validate_token,
    write_token,
)
from version import __version__

T = TypeVar("T")


class TerminalUI:
    """Small stdlib-only terminal UI; non-TTY output stays readable and scriptable."""

    def __init__(self) -> None:
        self.tty = sys.stdout.isatty()
        self.colors = self.tty and os.getenv("NO_COLOR") is None

    def paint(self, value: str, color: str) -> str:
        if not self.colors:
            return value
        codes = {
            "cyan": "36",
            "blue": "34",
            "green": "32",
            "yellow": "33",
            "red": "31",
            "dim": "2",
        }
        return f"\033[{codes[color]}m{value}\033[0m"

    def banner(self) -> None:
        art = (
            "███████╗ ██████╗ ██████╗ ███╗   ███╗███████╗███████╗██╗  ██╗",
            "██╔════╝██╔═══██╗██╔══██╗████╗ ████║██╔════╝██╔════╝██║  ██║",
            "█████╗  ██║   ██║██████╔╝██╔████╔██║█████╗  ███████╗███████║",
            "██╔══╝  ██║   ██║██╔══██╗██║╚██╔╝██║██╔══╝  ╚════██║██╔══██║",
            "██║     ╚██████╔╝██║  ██║██║ ╚═╝ ██║███████╗███████║██║  ██║",
            "╚═╝      ╚═════╝ ╚═╝  ╚═╝╚═╝     ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝",
        )
        block = max(len(line) for line in art)
        try:
            term = shutil.get_terminal_size(fallback=(80, 20)).columns
        except Exception:
            term = 80
        width = min(term, 100)
        indent = " " * max(0, (width - block) // 2)

        def center(text: str) -> str:
            return indent + " " * max(0, (block - len(text)) // 2) + text

        print(self.paint("\n".join(indent + line for line in art), "yellow"))
        print(self.paint(center("MCP CONNECTOR  •  LOCAL STDIO BRIDGE"), "dim"))
        print(self.paint(center("─" * block), "yellow"))
        print(self.paint(center(f"Setup wizard  |  v{__version__}"), "yellow"))
        print()

    def step(self, index: int, total: int, label: str) -> None:
        bar = "■" * index + "□" * (total - index)
        print(f"\n{self.paint(f'[{bar}]', 'blue')}  {self.paint(label, 'cyan')}")

    def success(self, message: str) -> None:
        print(f"  {self.paint('✓', 'green')} {message}")

    def warning(self, message: str) -> None:
        print(f"  {self.paint('!', 'yellow')} {message}")

    def error(self, message: str) -> None:
        print(f"  {self.paint('✗', 'red')} {message}", file=sys.stderr)

    async def spin(self, label: str, operation: Awaitable[T]) -> T:
        task = asyncio.ensure_future(operation)
        if not self.tty:
            print(f"  {label}...", flush=True)
            return await task

        frames = ("◐", "◓", "◑", "◒")
        index = 0
        try:
            while not task.done():
                frame = frames[index % len(frames)]
                print(f"\r  {self.paint(frame, 'cyan')} {label}", end="", flush=True)
                index += 1
                await asyncio.sleep(0.09)
            result = await task
            print(f"\r  {self.paint('✓', 'green')} {label}{' ' * 16}")
            return result
        except Exception:
            print(f"\r  {self.paint('✗', 'red')} {label}{' ' * 16}")
            raise


async def _probe_remote(endpoint: str, token: str) -> int:
    """Initialize the remote MCP session and read the complete tools catalog."""
    from remote_client import RemoteMCPClient
    from tools import RemoteToolRegistry

    config = BridgeConfig(
        remote_url=validate_endpoint(endpoint),
        token=validate_token(token),
        connect_timeout=15.0,
        read_timeout=30.0,
    )
    async with RemoteMCPClient(config) as remote:
        registry = RemoteToolRegistry(remote, config.tool_cache_ttl)
        await registry.refresh()
        count = 0
        cursor: str | None = None
        while True:
            page = await registry.list_page(cursor)
            count += len(page.tools)
            cursor = page.next_cursor
            if cursor is None:
                return count


def _probe(endpoint: str, token: str, ui: TerminalUI, label: str) -> int:
    try:
        return asyncio.run(ui.spin(label, _probe_remote(endpoint, token)))
    except Exception as exc:
        # Remote errors can contain request details. Show only a safe class and bounded message.
        if isinstance(exc, ConfigurationError):
            raise
        if type(exc).__name__ in {"RemoteConnectionError", "RemoteCatalogError"}:
            raise ConfigurationError(str(exc)) from exc
        raise ConfigurationError(f"Remote validation failed ({type(exc).__name__})") from exc


def _masked_input(prompt: str) -> str:
    """Read a secret from the terminal, echoing one * per character."""
    if os.name != "nt" and sys.stdin.isatty():
        try:
            import termios
            import tty
        except ImportError:
            return getpass.getpass(prompt)
        fd = sys.stdin.fileno()
        previous = termios.tcgetattr(fd)
        chars: list[str] = []
        try:
            tty.setraw(fd)
            sys.stdout.write(prompt)
            sys.stdout.flush()
            while True:
                char = sys.stdin.read(1)
                if char in {"\r", "\n", "\x04"}:
                    break
                if char == "\x03":
                    raise KeyboardInterrupt
                if char in {"\x7f", "\b"}:
                    if chars:
                        chars.pop()
                        sys.stdout.write("\b \b")
                        sys.stdout.flush()
                elif char >= " ":
                    chars.append(char)
                    sys.stdout.write("*")
                    sys.stdout.flush()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, previous)
            sys.stdout.write("\n")
            sys.stdout.flush()
        return "".join(chars)
    return getpass.getpass(prompt)


def _ask_token(current_token: str | None = None) -> str:
    if current_token:
        keep = input("  Keep the saved token? [Y/n]: ").strip().lower()
        if keep in {"", "y", "yes"}:
            return current_token

    return validate_token(_masked_input("  Personal ForMesh3D MCP token (hidden): "))


def _save_credentials(endpoint: str, token: str) -> None:
    """Update keyring and endpoint while preserving the old token on config-write failure."""
    previous_token = read_token()
    try:
        write_token(token)
        save_settings(endpoint)
    except BaseException:
        # Also runs on Ctrl+C so a half-written setup leaves no stale token behind.
        try:
            if previous_token is None:
                from config import delete_token

                delete_token()
            else:
                write_token(previous_token)
        except Exception as rollback_error:
            logging.getLogger(__name__).error(
                "Could not roll back the OS keyring update (%s)", type(rollback_error).__name__
            )
        raise


def _endpoint_from_settings() -> str:
    endpoint = os.getenv("FORMESH_MCP_URL", "").strip() or stored_env("FORMESH_MCP_URL").strip()
    if not endpoint:
        endpoint = load_settings().get("endpoint", "")
    if not endpoint:
        raise ConfigurationError("No endpoint configured; run `fm3d --setup`")
    return validate_endpoint(endpoint)


def _token_from_settings() -> str:
    token = os.getenv("FORMESH_MCP_TOKEN") or stored_env("FORMESH_MCP_TOKEN") or read_token()
    if not token:
        raise ConfigurationError("No personal MCP token configured; run `fm3d --setup`")
    return validate_token(token)


_AGENTS = (
    "antigravity",
    "claude",
    "claude-desktop",
    "cursor",
    "gemini",
    "opencode",
    "windsurf",
)


def _agent_config(name: str) -> tuple[Path, str]:
    """Return (config path, config style) for a supported MCP client."""
    home = Path.home()
    config_home = Path(os.getenv("XDG_CONFIG_HOME", home / ".config"))
    if name in {"claude", "claude-code"}:
        return home / ".claude.json", "mcpServers"
    if name == "claude-desktop":
        if sys.platform == "win32":
            base = Path(os.getenv("APPDATA", home / "AppData" / "Roaming"))
        elif sys.platform == "darwin":
            base = home / "Library" / "Application Support"
        else:
            base = config_home
        return base / "Claude" / "claude_desktop_config.json", "mcpServers"
    if name == "cursor":
        return home / ".cursor" / "mcp.json", "mcpServers"
    if name == "antigravity":
        return home / ".gemini" / "config" / "mcp_config.json", "mcpServers"
    if name == "windsurf":
        return home / ".codeium" / "windsurf" / "mcp_config.json", "mcpServers"
    if name == "gemini":
        return home / ".gemini" / "settings.json", "mcpServers"
    if name == "opencode":
        return config_home / "opencode" / "opencode.json", "opencode"
    raise ConfigurationError(f"Unknown agent {name!r}; use one of: {', '.join(_AGENTS)}")


def _agent_entry(style: str) -> dict:
    # No token here: fm3d reads its own keyring/token file, so the secret stays in one place.
    if style == "opencode":
        return {"type": "local", "command": ["fm3d"], "environment": {}, "enabled": True}
    return {"command": "fm3d", "args": [], "env": {}}


def register_agent(name: str, ui: TerminalUI) -> None:
    """Add or replace the formesh3d server entry in an MCP client config."""
    path, style = _agent_config(name)
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigurationError(f"{path} is not readable JSON; fix or remove it first") from exc
        if not isinstance(data, dict):
            raise ConfigurationError(f"{path} must contain a JSON object")
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    root_key = "mcp" if style == "opencode" else "mcpServers"
    servers = data.setdefault(root_key, {})
    if not isinstance(servers, dict):
        raise ConfigurationError(f"{path}: {root_key!r} must be a JSON object")
    servers["formesh3d"] = _agent_entry(style)
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.parent.chmod(0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
    ui.success(f"Registered fm3d in {path}")
    ui.warning("Restart the MCP client so it picks up the new server")


def _skills_source() -> Path | None:
    for root in (data_dir() / "skills", Path(__file__).resolve().parent.parent / "skills"):
        if (root / "formesh3d" / "SKILL.md").is_file():
            return root
    return None


def install_skills(agent: str | None, ui: TerminalUI) -> None:
    """Copy skills/ and slash commands into the selected client's global directories."""
    source = _skills_source()
    if source is None:
        ui.warning("No skills folder found; keep skills/formesh3d/SKILL.md in the repository")
        return
    if agent == "opencode":
        base = Path(os.getenv("XDG_CONFIG_HOME", Path.home() / ".config")) / "opencode"
        skill_dir, command_dir = base / "skill" / "formesh3d", base / "command"
    elif agent == "claude":
        base = Path.home() / ".claude"
        skill_dir, command_dir = base / "skills" / "formesh3d", base / "commands"
    else:
        skill_dir, command_dir = config_dir() / "skills" / "formesh3d", None
    shutil.copytree(source / "formesh3d", skill_dir, dirs_exist_ok=True)
    if command_dir is not None:
        command_dir.mkdir(parents=True, exist_ok=True)
        for item in (source / "formesh3d" / "commands").glob("*.md"):
            shutil.copy2(item, command_dir / item.name)
    ui.success(f"Skills installed at {skill_dir}")


def run_install_skills(ui: TerminalUI, agent: str | None = None) -> int:
    if agent is None:
        raise ConfigurationError("--agent is required with --install-skills")
    install_skills(agent, ui)
    return 0


def run_agent(name: str, ui: TerminalUI) -> int:
    _agent_config(name)
    if not (
        os.getenv("FORMESH_MCP_URL")
        or stored_env("FORMESH_MCP_URL")
        or load_settings().get("endpoint")
    ):
        ui.warning("No endpoint configured yet; pass --endpoint or run fm3d --setup")
    register_agent(name, ui)
    install_skills(name, ui)
    return 0


def run_status() -> int:
    endpoint = (
        os.getenv("FORMESH_MCP_URL", "").strip()
        or stored_env("FORMESH_MCP_URL").strip()
        or load_settings().get("endpoint", "")
    )
    env_token = bool(os.getenv("FORMESH_MCP_TOKEN") or stored_env("FORMESH_MCP_TOKEN"))
    stored_token = None if env_token else read_token()
    if env_token:
        token_source = "env"
    elif stored_token:
        token_source = "keyring" if keyring_available() else "file"
    else:
        token_source = "none"
    print(
        json.dumps(
            {
                "configured": bool(endpoint and (env_token or stored_token)),
                "endpoint": endpoint,
                "token_source": token_source,
                "env_file": str(env_file()),
                "version": __version__,
            }
        )
    )
    return 0


def _require_interactive() -> None:
    if not sys.stdin.isatty():
        raise ConfigurationError(
            "Interactive terminal required; pass --endpoint and --token for non-interactive setup"
        )


def run_setup(
    ui: TerminalUI,
    *,
    endpoint: str | None = None,
    token: str | None = None,
    agent: str | None = None,
) -> int:
    if sys.stdout.isatty():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()
    ui.banner()
    has_keyring = keyring_available()
    previous_endpoint = load_settings().get("endpoint", "")
    previous_token = read_token()
    print(ui.paint("  Connect this local bridge to your ForMesh3D server.", "dim"))
    if has_keyring:
        print("  The endpoint is stored in your user config; the token stays in your OS keyring.\n")
    else:
        print("  The endpoint and token are stored in your user config with owner-only permissions")
        print("  because no OS keyring is available on this host.\n")

    if endpoint:
        endpoint = validate_endpoint(endpoint)
    else:
        _require_interactive()
        raw_endpoint = input(
            f"  Streamable HTTP endpoint [{previous_endpoint or 'https://your-host/mcp'}]: "
        ).strip()
        endpoint = validate_endpoint(raw_endpoint or previous_endpoint)

    if token is not None:
        token = validate_token(token)
    else:
        token = stored_env("FORMESH_MCP_TOKEN") or previous_token
        if token is None and sys.stdin.isatty():
            token = _ask_token(previous_token)
        if token is not None:
            token = validate_token(token)

    if token:
        ui.step(1, 3, "Validating endpoint and token")
        count = _probe(endpoint, token, ui, "Connecting to remote MCP and discovering tools")
        ui.success(f"Remote authentication verified; discovered {count} tools")
    else:
        ui.step(1, 3, "Saving the endpoint (token not configured yet)")
        count = 0

    ui.step(2, 3, "Saving configuration securely")
    if token:
        _save_credentials(endpoint, token)
        ui.success(f"Endpoint saved to {config_dir() / 'config.json'}")
        if has_keyring:
            ui.success("Personal token saved to the OS keyring (never written to a config file)")
        else:
            ui.success("Personal token saved with owner-only permissions (0600)")
            ui.warning("No OS keyring found; the token file is protected by file permissions only")
    else:
        save_settings(endpoint)
        ui.success(f"Endpoint saved to {config_dir() / 'config.json'}")
        ui.warning("No token configured yet; remote probe skipped")
        print(
            ui.paint(
                f"  Add your personal token to {env_file()}:\n"
                "  FORESH_MCP_TOKEN=<your-token>",
                "yellow",
            )
        )

    ui.step(3, 3, "Building the native terminal command")
    executable = compile_native_cli(ui)
    if executable:
        ui.success(f"Native command ready: {executable}")
    else:
        ui.warning("Native build was unavailable; the Python launcher remains installed")

    if agent:
        register_agent(agent, ui)
        install_skills(agent, ui)

    print("\n" + ui.paint("  SETUP COMPLETE", "green"))
    print("  Start the MCP bridge with: fm3d")
    print("  Re-run setup any time with: fm3d --setup")
    print("  Change endpoint with:       fm3d --endpoint https://host/mcp")
    print("  Rotate token with:          fm3d --token")
    print("  Show status as JSON:        fm3d --status")
    if not token:
        print(
            f"  Token still needed:         add FORESH_MCP_TOKEN to {env_file()} and restart the client"
        )
    print()
    return 0


def run_endpoint(
    endpoint: str, ui: TerminalUI, *, token_value: str | None = None, agent: str | None = None
) -> int:
    safe_endpoint = validate_endpoint(endpoint)
    if token_value is not None:
        token = validate_token(token_value)
        count = _probe(safe_endpoint, token, ui, "Testing the new endpoint and token")
        _save_credentials(safe_endpoint, token)
        ui.success(f"Endpoint and token saved. Remote catalog exposes {count} tools")
    else:
        token = _token_from_settings()
        count = _probe(safe_endpoint, token, ui, "Testing the new endpoint")
        save_settings(safe_endpoint)
        ui.success(f"Endpoint updated. Remote catalog currently exposes {count} tools")
    if agent:
        register_agent(agent, ui)
    return 0


def run_token(ui: TerminalUI, value: str | None = None, agent: str | None = None) -> int:
    endpoint = _endpoint_from_settings()
    if value is None:
        _require_interactive()
        token = _ask_token()
    else:
        token = validate_token(value)
    _probe(endpoint, token, ui, "Verifying the new token")
    write_token(token)
    ui.success("Token rotated and saved")
    if agent:
        register_agent(agent, ui)
    return 0


def _managed_source() -> Path:
    return data_dir() / "source"


def _installed_source() -> Path | None:
    """Directory recorded by uv when the tool was installed from a source tree."""
    uv = shutil.which("uv")
    if not uv:
        return None
    try:
        result = subprocess.run(
            [uv, "tool", "dir"], check=False, capture_output=True, text=True, timeout=10
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        receipt = Path(result.stdout.strip()) / "formesh3d-mcp" / "uv-receipt.toml"
        data = tomllib.loads(receipt.read_text(encoding="utf-8"))
        directory = data["tool"]["requirements"][0]["directory"]
        return Path(directory)
    except (
        OSError,
        KeyError,
        IndexError,
        TypeError,
        tomllib.TOMLDecodeError,
        subprocess.TimeoutExpired,
    ):
        return None


def _rebuild(source: Path, ui: TerminalUI) -> int:
    uv = shutil.which("uv")
    if not uv:
        raise ConfigurationError("uv is not available; reinstall with install.sh")
    if not (source / "pyproject.toml").is_file():
        raise ConfigurationError(f"Source tree not found at {source}")
    # uv keys cached builds by package version, so clear ours or same-version edits stay stale.
    subprocess.run([uv, "cache", "clean", "formesh3d-mcp"], check=False, capture_output=True)
    command = [
        uv,
        "tool",
        "install",
        "--force",
        "--python",
        "3.11",
        "--with",
        "Nuitka>=4.4,<5",
        str(source),
    ]
    result = _run_animated_process(command, ui, "Rebuilding fm3d from source", timeout=1800)
    if result.returncode != 0:
        ui.error("Rebuild failed")
        sys.stderr.write(result.stdout)
        return 1
    ui.success("fm3d was rebuilt from the current source")
    return 0


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    git = shutil.which("git")
    if not git:
        raise ConfigurationError("git is not available")
    return subprocess.run([git, *args], check=False, capture_output=True, text=True, timeout=300)


def run_update(ui: TerminalUI) -> int:
    managed = _managed_source()
    source = managed
    if not (managed / ".git").is_dir():
        recorded = _installed_source()
        if recorded is None or not (recorded / ".git").is_dir():
            raise ConfigurationError("No git source checkout found; run `bash install.sh update`")
        source = recorded

    ui.step(1, 2, "Fetching the latest source")
    if source == managed:
        # Managed checkout: always match the remote tip, discarding local drift.
        result = _git("-C", str(source), "fetch", "--depth", "1", "origin")
        if result.returncode == 0:
            result = _git("-C", str(source), "checkout", "-q", "--detach", "FETCH_HEAD")
    else:
        # User's own checkout: fast-forward only, never discard their work.
        result = _git("-C", str(source), "pull", "--ff-only")
    if result.returncode != 0:
        raise ConfigurationError(f"Could not update {source} ({result.stderr.strip()[:200]})")

    ui.step(2, 2, "Reinstalling fm3d")
    return _rebuild(source, ui)


def run_reinstall(ui: TerminalUI) -> int:
    source = _managed_source()
    if not (source / "pyproject.toml").is_file():
        source = _installed_source() or source
    return _rebuild(source, ui)


def run_uninstall(ui: TerminalUI) -> int:
    ui.step(1, 1, "Removing ForMesh3D MCP")
    delete_token()
    bin_dir = _uv_tool_bin()
    uv = shutil.which("uv")
    if uv:
        subprocess.run(
            [uv, "tool", "uninstall", "formesh3d-mcp"],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    for name in ("fm3d", "formesh3d"):
        (bin_dir / name).unlink(missing_ok=True)
    for path in (config_dir(), data_dir()):
        shutil.rmtree(path, ignore_errors=True)
    ui.success("fm3d, saved settings, source checkout and token were removed")
    return 0


def _uv_tool_bin() -> Path:
    uv = shutil.which("uv")
    if uv:
        try:
            result = subprocess.run(
                [uv, "tool", "dir", "--bin"],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and result.returncode == 0 and result.stdout.strip():
            return Path(result.stdout.strip())
    return Path.home() / ".local" / "bin"


def _nuitka_command(build_root: Path, source: Path, *, platform: str | None = None) -> list[str]:
    """Build the platform-accurate Nuitka standalone compilation command."""
    target_platform = sys.platform if platform is None else platform
    command = [
        sys.executable,
        "-m",
        "nuitka",
        "--mode=standalone",
        "--output-dir",
        str(build_root),
        "--output-filename=fm3d",
        "--include-package=keyring.backends",
        "--include-distribution-metadata=keyring",
        "--include-distribution-metadata=mcp",
        "--include-distribution-metadata=httpx2",
    ]
    if target_platform.startswith("linux"):
        command.extend(
            [
                "--include-package=secretstorage",
                "--include-distribution-metadata=secretstorage",
            ]
        )
    command.append(str(source))
    return command


def _is_owned_launcher(command_path: Path, native_root: Path) -> bool:
    """Return True if an existing launcher belongs to ForMesh3D MCP."""
    try:
        resolved = command_path.resolve(strict=True)
        resolved_native = native_root.resolve()
        if resolved == resolved_native or resolved_native in resolved.parents:
            return True
        content = resolved.read_text(encoding="utf-8", errors="ignore")[:8192]
        return "from main import main" in content or "formesh3d-mcp" in str(resolved)
    except (OSError, RuntimeError):
        return False


def _run_animated_process(
    command: list[str],
    ui: TerminalUI,
    label: str,
    *,
    timeout: float,
) -> subprocess.CompletedProcess[str]:
    """Run a build command with a live spinner while keeping its output off-screen."""
    frames = ("◐", "◓", "◑", "◒")
    started = time.monotonic()
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as output:
        process = subprocess.Popen(
            command,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
        )
        frame_index = 0
        if not ui.tty:
            print(f"  {label}...", flush=True)
        try:
            while process.poll() is None:
                if time.monotonic() - started > timeout:
                    process.kill()
                    process.wait()
                    raise subprocess.TimeoutExpired(command, timeout)
                if ui.tty:
                    frame = frames[frame_index % len(frames)]
                    print(f"\r  {ui.paint(frame, 'cyan')} {label}", end="", flush=True)
                    frame_index += 1
                time.sleep(0.09)
        except BaseException:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            raise
        if ui.tty:
            symbol = "✓" if process.returncode == 0 else "✗"
            color = "green" if process.returncode == 0 else "red"
            print(f"\r  {ui.paint(symbol, color)} {label}{' ' * 16}")
        output.seek(0)
        captured = output.read()
    return subprocess.CompletedProcess(command, process.returncode or 0, captured, "")


def _benchmark_command(command: list[str]) -> float | None:
    samples: list[float] = []
    for _ in range(3):
        started = time.perf_counter()
        try:
            check = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        samples.append(time.perf_counter() - started)
        if check.returncode != 0:
            return None
    return statistics.median(samples)


def compile_native_cli(ui: TerminalUI) -> Path | None:
    """Build and benchmark a same-machine standalone binary; retain Python on failure."""
    installed_binary = data_dir() / "native" / "fm3d"
    try:
        if installed_binary.is_file() and Path(sys.argv[0]).resolve() == installed_binary.resolve():
            ui.success("The compiled launcher is already active; no rebuild is needed")
            return installed_binary
    except OSError:
        pass

    if importlib.util.find_spec("nuitka") is None:
        ui.warning("Nuitka is not installed in this environment")
        return None
    if os.name == "nt":
        ui.warning("Automatic native compilation currently targets Unix-like hosts")
        return None
    if not any(shutil.which(name) for name in ("gcc", "clang", "cc")):
        ui.warning("No C compiler found; install GCC or Clang to enable native startup")
        return None

    source = Path(__file__).with_name("entry.py")
    if not source.is_file():
        ui.warning("Native entry source is missing; retaining the Python command")
        return None

    destination_root = data_dir()
    try:
        destination_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name != "nt":
            destination_root.chmod(0o700)
    except OSError as exc:
        ui.warning(f"Cannot prepare the native build directory ({type(exc).__name__})")
        return None

    with tempfile.TemporaryDirectory(prefix=".fm3d-build-", dir=destination_root) as temp_name:
        build_root = Path(temp_name)
        command = _nuitka_command(build_root, source)
        try:
            result = _run_animated_process(
                command,
                ui,
                "Compiling the native CLI (this is a one-time build)",
                timeout=1800,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            ui.warning(f"Native compilation could not complete ({type(exc).__name__})")
            return None
        if result.returncode != 0:
            detail = result.stdout.strip().splitlines()[-1:]
            ui.warning("Native compilation failed; Python launcher remains active")
            if detail:
                ui.warning(detail[0][:240])
            return None

        binary = next(
            (
                path
                for path in build_root.rglob("fm3d")
                if path.is_file() and os.access(path, os.X_OK)
            ),
            None,
        )
        if binary is None:
            ui.warning("Nuitka completed but produced no executable named fm3d")
            return None

        for smoke_arg in ("--version", "--help"):
            try:
                smoke = subprocess.run(
                    [str(binary), smoke_arg],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
            except (OSError, subprocess.TimeoutExpired):
                ui.warning(f"Compiled executable did not complete its {smoke_arg} smoke test")
                return None
            if smoke.returncode != 0:
                ui.warning(f"Compiled executable failed its {smoke_arg} smoke test")
                return None

        python_startup = _benchmark_command([sys.executable, str(source), "--version"])
        native_startup = _benchmark_command([str(binary), "--version"])
        if python_startup is None or native_startup is None or native_startup >= python_startup:
            ui.warning("Native CLI did not beat the startup benchmark; keeping Python launchers")
            return None
        ui.success(
            f"Startup median: Python {python_startup * 1000:.1f} ms → "
            f"native {native_startup * 1000:.1f} ms"
        )

        bundle = binary.parent
        staged_bundle = destination_root / f".native-{os.getpid()}"
        final_bundle = destination_root / "native"
        backup_bundle = destination_root / f".native-old-{os.getpid()}"
        shutil.rmtree(staged_bundle, ignore_errors=True)
        shutil.rmtree(backup_bundle, ignore_errors=True)
        try:
            shutil.copytree(bundle, staged_bundle)
            if final_bundle.exists():
                os.replace(final_bundle, backup_bundle)
            try:
                os.replace(staged_bundle, final_bundle)
            except OSError:
                if backup_bundle.exists():
                    os.replace(backup_bundle, final_bundle)
                raise
            shutil.rmtree(backup_bundle, ignore_errors=True)
        except OSError as exc:
            shutil.rmtree(staged_bundle, ignore_errors=True)
            ui.warning(f"Could not install the native bundle ({type(exc).__name__})")
            return None

    executable = final_bundle / "fm3d"
    if not executable.is_file():
        ui.warning("Native executable could not be installed")
        return None

    bin_dir = _uv_tool_bin()
    bin_dir.mkdir(parents=True, exist_ok=True)
    for command_name in ("fm3d", "formesh3d"):
        command_path = bin_dir / command_name
        if (command_path.exists() or command_path.is_symlink()) and not _is_owned_launcher(
            command_path, destination_root
        ):
            ui.warning(f"Not replacing unrelated executable: {command_path}")
            continue
        temporary_link = bin_dir / f".{command_name}-{os.getpid()}"
        try:
            temporary_link.unlink(missing_ok=True)
            temporary_link.symlink_to(executable)
            os.replace(temporary_link, command_path)
        except OSError as exc:
            temporary_link.unlink(missing_ok=True)
            ui.warning(f"Could not replace {command_name} launcher ({type(exc).__name__})")

    return executable


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=Path(sys.argv[0]).name or "fm3d",
        description=(
            "ForMesh3D local STDIO bridge. Run without an option to start the MCP server."
        ),
        epilog=(
            "Options: --setup, --endpoint URL, --token [TOKEN], --agent NAME, --status, "
            "--update, --reinstall, --uninstall, --install-skills, --version. "
            "The default action starts the STDIO bridge."
        ),
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--setup",
        dest="setup",
        action="store_true",
        help="run the interactive first-time setup or reconfiguration wizard",
    )
    actions.add_argument(
        "--status",
        action="store_true",
        help="print configuration status as JSON (never includes the token)",
    )
    actions.add_argument(
        "--update",
        action="store_true",
        help="fetch the latest source from git and rebuild fm3d",
    )
    actions.add_argument(
        "--reinstall",
        action="store_true",
        help="rebuild fm3d from the current source tree",
    )
    actions.add_argument(
        "--uninstall",
        action="store_true",
        help="remove fm3d, saved settings, source checkout and token",
    )
    actions.add_argument(
        "--install-skills",
        action="store_true",
        help="copy skills and slash commands into agent directories",
    )
    parser.add_argument(
        "--endpoint",
        metavar="URL",
        help="validate and set the remote Streamable HTTP endpoint without prompts",
    )
    parser.add_argument(
        "--token",
        nargs="?",
        const="",
        metavar="TOKEN",
        help="set the personal token; omit the value to type it hidden",
    )
    parser.add_argument(
        "--agent",
        metavar="NAME",
        choices=_AGENTS,
        help="register fm3d in an MCP client config (opencode, claude, claude-desktop, cursor, antigravity, windsurf, gemini)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"ForMesh3D MCP {__version__}",
    )
    return parser


def _configure_logging(level: str = "WARNING") -> None:
    logging.basicConfig(
        level=getattr(logging, level),
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    ui = TerminalUI()

    try:
        if args.setup:
            return run_setup(ui, endpoint=args.endpoint, token=args.token or None, agent=args.agent)
        if args.status:
            return run_status()
        if args.update:
            return run_update(ui)
        if args.reinstall:
            return run_reinstall(ui)
        if args.uninstall:
            return run_uninstall(ui)
        if args.install_skills:
            return run_install_skills(ui, args.agent)
        if args.agent and args.endpoint is None and args.token is None:
            return run_agent(args.agent, ui)
        if args.endpoint is not None:
            return run_endpoint(
                args.endpoint, ui, token_value=args.token or None, agent=args.agent
            )
        if args.token is not None:
            return run_token(ui, args.token or None, args.agent)

        config = BridgeConfig.from_env()
        _configure_logging(config.log_level)
        # Keep MCP SDK and HTTP dependencies out of --help and configuration command startup.
        from app import run_stdio

        asyncio.run(run_stdio(config))
    except KeyboardInterrupt:
        ui.warning("Cancelled; any partial setup was rolled back.")
        return 130
    except ConfigurationError as exc:
        ui.error(str(exc))
        return 2
    except Exception as exc:
        _configure_logging("ERROR")
        logging.getLogger(__name__).error("Bridge stopped unexpectedly (%s)", type(exc).__name__)
        return 1
    return 0
