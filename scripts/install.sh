#!/usr/bin/env bash
set -Eeuo pipefail

readonly OWNER="Silentzx2"
readonly REPO="ForMesh3D-mcp"
readonly API_BASE="https://api.github.com/repos/\${OWNER}/\${REPO}"
readonly CODELOAD_BASE="https://codeload.github.com/\${OWNER}/\${REPO}/tar.gz"
ref="\${FORMESH3D_MCP_REF:-main}"
if [[ "$ref" == refs/* ]]; then
  archive_ref="$ref"
else
  archive_ref="refs/heads/\${ref}"
fi

fail() {
  printf 'formesh3d-mcp installer: %s\n' "$1" >&2
  exit 1
}

command -v curl >/dev/null 2>&1 || fail "curl is required."
command -v tar >/dev/null 2>&1 || fail "tar is required."

if [[ ! "$ref" =~ ^[A-Za-z0-9._/-]+$ || "$ref" == *".."* ]]; then
  fail "FORMESH3D_MCP_REF contains unsupported characters."
fi

if ! command -v uv >/dev/null 2>&1; then
  printf 'uv not found; installing it with the official Astral installer...\n' >&2
  curl --proto '=https' --tlsv1.2 -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="\${HOME}/.local/bin:\${HOME}/.cargo/bin:\${PATH}"
fi
command -v uv >/dev/null 2>&1 || fail "uv installation completed but its binary is not on PATH."

tmp_dir="$(mktemp -d)"
cleanup() { rm -rf "$tmp_dir"; }
trap cleanup EXIT HUP INT TERM
mkdir -p "$tmp_dir/source"

if [[ -n "\${GH_TOKEN:-}" ]]; then
  [[ "$GH_TOKEN" =~ ^[A-Za-z0-9_-]+$ ]] || fail "GH_TOKEN contains unsupported characters."
  # GitHub's API returns a short-lived archive redirect. Do not forward the token
  # to codeload.github.com: authenticate only the first API request.
  curl_config="$tmp_dir/github-curl.conf"
  umask 077
  printf 'header = "Accept: application/vnd.github+json"\nheader = "Authorization: Bearer %s"\n' \
    "$GH_TOKEN" > "$curl_config"
  archive_url="$(curl --config "$curl_config" --silent --show-error \
    --max-redirs 0 --output /dev/null --write-out '%{redirect_url}' \
    "\${API_BASE}/tarball/\${ref}")" || fail "GitHub archive request failed. Check GH_TOKEN and repository read access."
  [[ "$archive_url" == https://codeload.github.com/* ]] || fail "GitHub did not return an expected archive URL."
  curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
    "$archive_url" --output "$tmp_dir/source.tar.gz" \
    || fail "Could not download the repository archive."
else
  curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
    "\${CODELOAD_BASE}/\${archive_ref}" --output "$tmp_dir/source.tar.gz" \
    || fail "Could not download the public repository archive. If this repository is private, set GH_TOKEN with repository Contents: read permission."
fi

tar -xzf "$tmp_dir/source.tar.gz" --strip-components=1 -C "$tmp_dir/source" \
  || fail "Downloaded repository archive could not be extracted."
[[ -f "$tmp_dir/source/pyproject.toml" && -f "$tmp_dir/source/src/formesh3d_mcp/cli.py" ]] \
  || fail "Selected ref does not contain a valid formesh3d-mcp package."

printf 'Installing formesh3d-mcp from %s/%s (%s)...\n' "$OWNER" "$REPO" "$ref" >&2
uv tool install --force --python 3.11 "$tmp_dir/source" \
  || fail "uv could not install formesh3d-mcp. Check Python 3.11+ availability and network access to PyPI."

bin_dir="$(uv tool dir --bin)"
printf '\nInstalled successfully.\n' >&2
printf 'Command: formesh3d-mcp\n' >&2
if [[ ":\${PATH}:" != *":\${bin_dir}:"* ]]; then
  printf 'Add this directory to PATH if the command is not found: %s\n' "$bin_dir" >&2
fi
printf 'Configure FORMESH_MCP_URL and FORMESH_MCP_TOKEN in your MCP host.\n' >&2
