#!/usr/bin/env bash
set -Eeuo pipefail

readonly OWNER="Silentzx2"
readonly REPO="ForMesh3D-mcp"
readonly REPO_URL="https://github.com/${OWNER}/${REPO}.git"
readonly SRC_DIR="${HOME}/.local/share/formesh3d/source"
readonly INSTALLER_VERSION="1.0.0"
ref="${FORMESH3D_MCP_REF:-main}"

fail() {
  printf '%s ❌  [ForMesh3D] %s%s\n' "$C_RED" "$1" "$C_RESET" >&2
  exit 1
}

command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v git >/dev/null 2>&1 || fail "git is required."
[[ "$ref" =~ ^[A-Za-z0-9._/-]+$ && "$ref" != *".."* ]] || fail "Invalid FORMESH3D_MCP_REF."

# Single accent color: yellow
C_RESET=$'\033[0m'
C_BOLD=$'\033[1m'
C_DIM=$'\033[2m'       # dim gray
C_ACCENT=$'\033[33m' # yellow accent
C_GREEN=$'\033[32m'
C_WHITE=$'\033[38;2;255;255;255m'   # truecolor white for progress bar
C_YELLOW=$'\033[33m'
C_RED=$'\033[31m'

# Temp dir for installer logs, cleaned up on exit.
TMP_DIR="$(mktemp -d)"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT HUP INT TERM

is_tty() { [[ -t 1 ]]; }
is_tty && printf '\033[2J\033[H'

progress() {
  local current="$1" total="$2" label="$3"
  local filled=$(( current * 20 / total ))
  local empty=$(( 20 - filled ))
  local bar="" i
  for ((i=0; i<filled; i++)); do bar+="█"; done
  for ((i=0; i<empty; i++)); do bar+="░"; done
  printf '  %s[%s%s%s] %d%% %s%s\n' "$C_WHITE" "$C_WHITE" "$bar" "$C_WHITE" "$(( current * 100 / total ))" "$label" "$C_RESET" >&2
}

step() {
  local label="$1"; local current="${2:-}"; local total="${3:-}"
  if [[ -n "$current" && -n "$total" ]]; then
    progress "$current" "$total" "$label"
    printf '\n' >&2
  fi
  printf '\n  %s🔧  ▌%s %s%s\n' "$C_ACCENT" "$C_RESET" "$C_ACCENT" "$label" >&2
}

ok() {
  printf '  %s✅  %s%s\n' "$C_GREEN" "$C_RESET" "$1" >&2
}

warn() {
  printf '  %s⚠️  %s%s\n' "$C_YELLOW" "$C_RESET" "$1" >&2
}

info() {
  printf '  %sℹ️  %s%s\n' "$C_DIM" "$C_RESET" "$1" >&2
}

spin() {
  local label="$1"; shift
  local log
  log="$(mktemp)"
  local frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠶' '⠵' '⠷' '⠻')
  local i=0 pid rc
  if is_tty; then
    "$@" >"$log" 2>&1 &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      printf '\r  %s%s%s %s' "$C_ACCENT" "${frames[i % ${#frames[@]}]}" "$C_RESET" "$label" >&2
      i=$((i + 1))
      sleep 0.1
    done
    wait "$pid"; rc=$?
    if [[ $rc -eq 0 ]]; then
      printf '\r  %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$label" >&2
      rm -f "$log"
    else
      printf '\r  %s❌  %s\n' "$C_RED" "$label" >&2
      printf '\n%sError details (%s):%s\n' "$C_RED" "$log" "$C_RESET" >&2
      sed 's/^/    /' "$log" >&2
      printf '\n' >&2
    fi
    return "$rc"
  else
    printf '  %s... %s\n' "$label" >&2
    "$@" >"$log" 2>&1; rc=$?
    if [[ $rc -ne 0 ]]; then
      printf '%s%s%s\n' "$C_RED" "$log" "$C_RESET" >&2
      sed 's/^/    /' "$log" >&2
      printf '\n' >&2
    fi
    rm -f "$log"
    return "$rc"
  fi
}

ensure_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    step "Installing uv"
    if is_tty; then
      (curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh | sh) >/tmp/fm3d-install.log 2>&1 &
      pid=$!
      i=0
      frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠶' '⠵' '⠷' '⠻')
      while kill -0 "$pid" 2>/dev/null; do
        printf '\r  %s%s%s Installing uv' "$C_ACCENT" "${frames[i % ${#frames[@]}]}" "$C_RESET" >&2
        i=$((i + 1)); sleep 0.1
      done
      wait "$pid"; uv_rc=$?
      printf '\r  %s✓%s Installing uv\n' "$C_GREEN" "$C_RESET"
      [[ $uv_rc -eq 0 ]] || fail "uv could not be installed. See /tmp/fm3d-install.log"
    else
      printf '  %s... Installing uv\n'
      curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh | sh \
        || fail "uv could not be installed."
    fi
    export PATH="${HOME}/.local/bin:${HOME}/.cargo/bin:${PATH}"
  fi
  command -v uv >/dev/null 2>&1 || fail "uv is not available after installation."
}

ensure_keyring() {
  # Linux token storage needs a Secret Service provider; otherwise fm3d uses a 0600 token file.
  [[ "$(uname -s)" == "Linux" ]] || return 0
  command -v gnome-keyring-daemon >/dev/null 2>&1 && return 0
  if ! command -v apt-get >/dev/null 2>&1 || ! sudo -n true 2>/dev/null; then
    info "No OS keyring found; setup will store the token in an owner-only (0600) file."
    return 0
  fi
  step "Installing credential store"
  spin "Installing gnome-keyring" sudo -n apt-get install -y -qq gnome-keyring libsecret-tools \
    || warn "gnome-keyring install failed; setup will use an owner-only (0600) token file."
}

fetch_source() {
  # If this script lives in a source checkout, install that local tree as-is.
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  if [[ -f "$here/pyproject.toml" && -f "$here/src/entry.py" ]]; then
    step "Using local source" 1 3
    # Copy skills to persistent data dir for --install-skills
    local data_dir="${HOME}/.local/share/formesh3d"
    mkdir -p "$data_dir"
    if [[ -d "$here/skills" ]]; then
      cp -r "$here/skills" "$data_dir/" 2>/dev/null || true
    fi
    printf '%s' "$here"
    return 0
  fi

  # Persistent checkout: re-runs update it with git instead of re-downloading a tarball.
  if [[ -d "$SRC_DIR/.git" ]]; then
    step "Updating source checkout" 1 3
    spin "Fetching ${ref}" git -C "$SRC_DIR" fetch --depth 1 origin "$ref" \
      || fail "Could not fetch ${ref} from ${REPO_URL}"
    git -C "$SRC_DIR" checkout -q --detach FETCH_HEAD \
      || fail "Could not check out ${ref} in ${SRC_DIR}"
  else
    step "Cloning source" 1 3
    mkdir -p "$(dirname "$SRC_DIR")"
    spin "Cloning ${ref}" git clone --depth 1 --branch "$ref" "$REPO_URL" "$SRC_DIR" \
      || fail "Could not clone ${REPO_URL} (ref: ${ref})."
  fi

  [[ -f "$SRC_DIR/pyproject.toml" && -f "$SRC_DIR/src/entry.py" ]] \
    || fail "The selected ref does not contain a valid ForMesh3D MCP source tree."

  # Copy skills to persistent data dir for --install-skills
  local data_dir="${HOME}/.local/share/formesh3d"
  mkdir -p "$data_dir"
  if [[ -d "$SRC_DIR/skills" ]]; then
    cp -r "$SRC_DIR/skills" "$data_dir/" 2>/dev/null || true
  fi

  printf '%s' "$SRC_DIR"
}

do_install() {
  local src_dir="$1"; local force="$2"
  local extra=()
  [[ "$force" == "1" ]] && extra=(--force)
  local label
  if [[ "$force" == "1" ]]; then label="Force reinstalling from latest source"; else label="Installing ForMesh3D MCP (with Nuitka)"; fi
  # uv caches local builds by version; clear ours so same-version source edits are rebuilt.
  uv cache clean formesh3d-mcp >/dev/null 2>&1 || true
  spin "$label" uv tool install --python 3.11 --with 'Nuitka>=4.4,<5' "${extra[@]}" "$src_dir" \
    || fail "uv could not install ForMesh3D MCP. Verify Python 3.11+ and package index access."
}

mode="${1:-}"
case "$mode" in
  -v|--version)
    printf 'ForMesh3D MCP installer %s\n' "$INSTALLER_VERSION"
    exit 0
    ;;
  -h|--help)
    printf '%s\n' "ForMesh3D MCP installer $INSTALLER_VERSION"
    printf '%s\n' ""
    printf '%s\n' "Usage: curl ... | bash [mode] [options]"
    printf '%s\n' ""
    printf '%s\n' "Modes:"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "install" "$C_RESET" "(default) install and run setup wizard"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "update"   "$C_RESET" "update an existing install to latest"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "reinstall" "$C_RESET" "force reinstall from latest source"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "rm"      "$C_RESET" "uninstall fm3d and formesh3d"
    printf '%s\n' ""
    printf '%s\n' "Options:"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "--version" "$C_RESET" "show installer version"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "--help"    "$C_RESET" "show this help"
    printf '%s\n' ""
    printf '%s\n' "Environment:"
    printf '  %s%-12s%s %s\n' "$C_ACCENT" "FORMESH3D_MCP_REF" "$C_RESET" "git ref to download (default: main)"
    exit 0
    ;;
  rm|--rm|uninstall|--uninstall) mode=rm ;;
  update|--update) mode=update ;;
  reinstall|--reinstall) mode=reinstall ;;
  install|--install|"") mode=install ;;
  *) fail "Unknown mode: ${mode:-}. Use: install | update | reinstall | rm" ;;
esac

printf '\n  %s🚀  ForMesh3D MCP%s\n' "$C_BOLD" "$C_RESET"
printf '  %sA fast local STDIO bridge — forwards your ForMesh3D remote MCP tools to Cursor, Claude Code, VS Code.%s\n' "$C_DIM" "$C_RESET"
printf '  %sNo CUDA, PyTorch, or model weights run locally.%s\n\n' "$C_DIM" "$C_RESET"

ensure_uv
ensure_keyring
bin_dir="$(uv tool dir --bin)"

case "$mode" in
  rm)
    step "Removing ForMesh3D MCP"
    if command -v fm3d >/dev/null 2>&1; then
      fm3d --uninstall >/dev/null 2>&1 || true
    fi
    uv tool uninstall formesh3d-mcp >/dev/null 2>&1 || true
    rm -f "$bin_dir/fm3d" "$bin_dir/formesh3d"
    rm -rf "${HOME}/.local/share/formesh3d" 2>/dev/null || true
    rm -rf "${XDG_CONFIG_HOME:-${HOME}/.config}/formesh3d" 2>/dev/null || true
    rm -rf "${HOME}/Library/Application Support/formesh3d" 2>/dev/null || true
    ok "Removed fm3d, formesh3d, source checkout, saved settings and token"
    info "Reinstall any time with: bash install.sh"
    printf '\n'
    exit 0
    ;;

esac

src_dir="$(fetch_source)"

if [[ "$mode" == "reinstall" ]] || [[ -x "$bin_dir/fm3d" ]]; then
  if [[ "$mode" != "reinstall" ]]; then
    warn "Already installed — updating to latest..."
  fi
  step "Updating ForMesh3D MCP" 3 3
  do_install "$src_dir" 1
else
  step "Installing bridge and native compiler" 3 3
  do_install "$src_dir" 0
fi

path_was_configured=false
if [[ ":${PATH}:" == *":${bin_dir}:"* ]]; then
  path_was_configured=true
fi
export PATH="${bin_dir}:${PATH}"

printf '\n'
ok "ForMesh3D MCP installed"
printf '  %s📦  Executables:%s %sfm3d%s  %sformesh3d%s\n' "$C_ACCENT" "$C_RESET" "$C_ACCENT" "$C_RESET" "$C_ACCENT" "$C_RESET"
if [[ "${path_was_configured}" != true ]]; then
  printf '  %s🛣️  Add to PATH:%s %s\n' "$C_YELLOW" "$C_RESET" "$bin_dir"
fi

if [[ "$mode" != "update" && "$mode" != "reinstall" ]]; then
  if [[ -r /dev/tty ]]; then
    "${bin_dir}/fm3d" --setup </dev/tty
  else
    warn "Setup needs an interactive terminal."
    printf '  Run after installation: %sfm3d --setup%s\n' "$C_ACCENT" "$C_RESET"
  fi
fi

printf '\n'
ok "Installation finished"
if [[ "$mode" == "update" || "$mode" == "reinstall" ]]; then
  printf '  %s🔄  Updated.%s Run %sfm3d%s to start the bridge.\n' "$C_YELLOW" "$C_RESET" "$C_ACCENT" "$C_RESET"
else
  printf '  %s▶️  Next step:%s run %sfm3d --setup%s to connect your ForMesh3D server.\n' "$C_DIM" "$C_RESET" "$C_ACCENT" "$C_RESET"
fi

# Agent cheat sheet (printed so an AI agent can pick the right flags)
printf '\n  %s📋  Agent cheat sheet:%s\n' "$C_ACCENT" "$C_RESET"
printf '  %sfm3d --status%s                           # JSON status\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --setup --endpoint URL --agent NAME%s  # Non-interactive setup + register\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --setup --endpoint URL --token TOKEN --agent NAME%s  # Full non-interactive\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --agent NAME%s                       # Register existing config\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --install-skills --agent NAME%s      # Install skills & slash commands\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --update%s                           # Git fetch + rebuild\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --reinstall%s                        # Force rebuild from source\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d --uninstall%s                        # Remove everything\n' "$C_WHITE" "$C_RESET"
printf '  %sfm3d%s                                    # Start the MCP bridge (STDIO)\n\n' "$C_WHITE" "$C_RESET"
