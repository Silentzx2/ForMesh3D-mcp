#!/usr/bin/env bash
set -Eeuo pipefail

readonly OWNER="Silentzx2"
readonly REPO="ForMesh3D-mcp"
readonly ARCHIVE_BASE="https://codeload.github.com/${OWNER}/${REPO}/tar.gz"
ref="${FORMESH3D_MCP_REF:-main}"

fail() {
  printf '\033[1;31m[ForMesh3D] %s\033[0m\n' "$1" >&2
  exit 1
}

command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v tar >/dev/null 2>&1 || fail "tar is required."
[[ "$ref" =~ ^[A-Za-z0-9._/-]+$ && "$ref" != *".."* ]] || fail "Invalid FORMESH3D_MCP_REF."

case "$ref" in
  refs/*) archive_ref="$ref" ;;
  *) archive_ref="refs/heads/${ref}" ;;
esac

printf '\033[1;36m\n  FORMESH 3D  /  MCP CONNECTOR\033[0m\n'
printf '\033[2m  Preparing the local bridge installer...\033[0m\n\n'

if ! command -v uv >/dev/null 2>&1; then
  printf '  Installing uv...\n' >&2
  curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="${HOME}/.local/bin:${HOME}/.cargo/bin:${PATH}"
fi
command -v uv >/dev/null 2>&1 || fail "uv is not available after installation."

tmp_dir="$(mktemp -d)"
cleanup() { rm -rf "$tmp_dir"; }
trap cleanup EXIT HUP INT TERM
mkdir -p "$tmp_dir/source"

curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
  "${ARCHIVE_BASE}/${archive_ref}" --output "$tmp_dir/source.tar.gz" \
  || fail "Could not download the source. This one-line installer works after the GitHub repository is public."

tar -xzf "$tmp_dir/source.tar.gz" --strip-components=1 -C "$tmp_dir/source" \
  || fail "The downloaded source archive could not be extracted."
[[ -f "$tmp_dir/source/pyproject.toml" && -f "$tmp_dir/source/src/entry.py" ]] \
  || fail "The selected ref does not contain a valid ForMesh3D MCP source tree."

printf '\033[1;36m  Installing the bridge and native compiler...\033[0m\n'
uv tool install --python 3.11 --with 'Nuitka>=4.4,<5' "$tmp_dir/source" \
  || fail "uv could not install ForMesh3D MCP. Verify Python 3.11+ and package index access."

bin_dir="$(uv tool dir --bin)"
path_was_configured=false
if [[ ":${PATH}:" == *":${bin_dir}:"* ]]; then
  path_was_configured=true
fi
export PATH="${bin_dir}:${PATH}"
printf '\n\033[1;32m  Package installed. Starting secure setup wizard...\033[0m\n'

if [[ -r /dev/tty ]]; then
  "${bin_dir}/fm3d" --setup </dev/tty
else
  printf '\nSetup needs an interactive terminal. Run this after installation:\n  fm3d --setup\n' >&2
fi

printf '\n\033[1;32m  ForMesh3D MCP installation finished.\033[0m\n'
if [[ "${path_was_configured}" != true ]]; then
  printf 'Add this directory to PATH: %s\n' "$bin_dir"
fi
