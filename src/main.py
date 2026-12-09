"""ForMesh3D MCP command line and interactive first-run setup."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import importlib.util
import logging
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Sequence
from pathlib import Path
from typing import TypeVar

from config import (
    BridgeConfig,
    ConfigurationError,
    config_dir,
    data_dir,
    load_settings,
    read_token,
    save_settings,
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
            "  ███████╗ ██████╗ ██████╗ ███╗   ███╗███████╗███████╗██╗  ██╗\n"
            "  ██╔════╝██╔═══██╗██╔══██╗████╗ ████║██╔════╝██╔════╝██║  ██║\n"
            "  █████╗  ██║   ██║██████╔╝██╔████╔██║█████╗  ███████╗███████║\n"
            "  ██╔══╝  ██║   ██║██╔══██╗██║╚██╔╝██║██╔══╝  ╚════██║██╔══██║\n"
            "  ██║     ╚██████╔╝██║  ██║██║ ╚═╝ ██║███████╗███████║██║  ██║\n"
            "  ╚═╝      ╚═════╝ ╚═╝  ╚═╝╚═╝     ╚═╝╚══════╝╚══════╝╚═╝  ╚═╝"
        )
        print(self.paint(art, "cyan"))
        print(self.paint("  MCP CONNECTOR  •  LOCAL STDIO BRIDGE", "dim"))
        print(self.paint("  ───────────────────────────────────────────────────────────", "blue"))
        print(f"  Setup wizard  |  v{__version__}\n")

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


def _ask_token(current_token: str | None = None) -> str:
    if current_token:
        keep = input("  Keep the token already stored in the OS keyring? [Y/n]: ").strip().lower()
        if keep in {"", "y", "yes"}:
            return current_token

    first = getpass.getpass("  Personal ForMesh3D MCP token (input hidden): ")
    second = getpass.getpass("  Confirm token: ")
    if first != second:
        raise ConfigurationError("The two token entries do not match")
    return validate_token(first)


def _save_credentials(endpoint: str, token: str) -> None:
    """Update keyring and endpoint while preserving the old token on config-write failure."""
    previous_token = read_token()
    try:
        write_token(token)
        save_settings(endpoint)
    except Exception:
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
    endpoint = os.getenv("FORMESH_MCP_URL", "").strip()
    if not endpoint:
        endpoint = load_settings().get("endpoint", "")
    if not endpoint:
        raise ConfigurationError("No endpoint configured; run `fm3d --setup`")
    return validate_endpoint(endpoint)


def _token_from_settings() -> str:
    token = os.getenv("FORMESH_MCP_TOKEN") or read_token()
    if not token:
        raise ConfigurationError("No personal MCP token configured; run `fm3d --setup`")
    return validate_token(token)


def run_setup(ui: TerminalUI) -> int:
    ui.banner()
    previous_endpoint = load_settings().get("endpoint", "")
    previous_token = read_token()
    print(ui.paint("  Connect this local bridge to your ForMesh3D server.", "dim"))
    print("  The endpoint is stored in your user config; the token stays in your OS keyring.\n")

    raw_endpoint = input(
        f"  Streamable HTTP endpoint [{previous_endpoint or 'https://your-host/mcp'}]: "
    ).strip()
    endpoint = validate_endpoint(raw_endpoint or previous_endpoint)
    token = _ask_token(previous_token)

    ui.step(1, 3, "Validating endpoint and token")
    count = _probe(endpoint, token, ui, "Connecting to remote MCP and discovering tools")
    ui.success(f"Remote authentication verified; discovered {count} tools")

    ui.step(2, 3, "Saving configuration securely")
    _save_credentials(endpoint, token)
    ui.success(f"Endpoint saved to {config_dir() / 'config.json'}")
    ui.success("Personal token saved to the OS keyring (never written to a config file)")

    ui.step(3, 3, "Building the native terminal command")
    executable = compile_native_cli(ui)
    if executable:
        ui.success(f"Native command ready: {executable}")
    else:
        ui.warning("Native build was unavailable; the Python launcher remains installed")

    print("\n" + ui.paint("  SETUP COMPLETE", "green"))
    print("  Start the MCP bridge with: fm3d")
    print("  Re-run setup any time with: fm3d --setup")
    print("  Change endpoint with:       fm3d --endpoint https://host/mcp")
    print("  Rotate token with:          fm3d --token\n")
    return 0


def run_endpoint(endpoint: str, ui: TerminalUI) -> int:
    safe_endpoint = validate_endpoint(endpoint)
    token = _token_from_settings()
    count = _probe(safe_endpoint, token, ui, "Testing the new endpoint")
    save_settings(safe_endpoint)
    ui.success(f"Endpoint updated. Remote catalog currently exposes {count} tools")
    return 0


def run_token(ui: TerminalUI) -> int:
    endpoint = _endpoint_from_settings()
    token = _ask_token()
    _probe(endpoint, token, ui, "Verifying the new token")
    write_token(token)
    ui.success("Token rotated and stored in the OS keyring")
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
            "Options: --setup, --endpoint URL, --token, --version. "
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
        "--endpoint",
        metavar="URL",
        help="validate and change the remote Streamable HTTP endpoint",
    )
    actions.add_argument(
        "--token",
        action="store_true",
        help="rotate the personal bearer token using hidden terminal input",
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
            return run_setup(ui)
        if args.endpoint:
            return run_endpoint(args.endpoint, ui)
        if args.token:
            return run_token(ui)

        config = BridgeConfig.from_env()
        _configure_logging(config.log_level)
        # Keep MCP SDK and HTTP dependencies out of --help and configuration command startup.
        from app import run_stdio

        asyncio.run(run_stdio(config))
    except KeyboardInterrupt:
        return 130
    except ConfigurationError as exc:
        ui.error(str(exc))
        return 2
    except Exception as exc:
        _configure_logging("ERROR")
        logging.getLogger(__name__).error("Bridge stopped unexpectedly (%s)", type(exc).__name__)
        return 1
    return 0
