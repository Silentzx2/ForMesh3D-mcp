# Troubleshooting

## Setup cannot access the keyring

The setup wizard uses a supported OS credential manager when one exists (GNOME Keyring/Secret Service or KWallet on Linux, macOS Keychain, Windows Credential Manager). If none is available, it saves the bearer token to a `token` file in the owner-only config directory (`0600` on POSIX) and prints a warning. Delete that file, or use `FORMESH_MCP_TOKEN`, if you do not want the token on disk.

## Endpoint validation fails

Use the full Streamable HTTP URL, normally `https://your-server.example/mcp`. URL query strings, fragments, embedded credentials and non-loopback plain HTTP are rejected. Run `fm3d --endpoint https://host/mcp` to probe and change the endpoint without rotating the token.

## Authentication fails or returns HTTP 404

ForMesh3D's remote `/mcp` listener intentionally returns **HTTP 404** when the Bearer token is missing, invalid, or rotated, or when `FORMESH_MCP_ENABLED=false` on the server. Verify the URL ends in `/mcp`, confirm MCP is enabled in the ForMesh3D header card, and run `fm3d --token` to enter and verify a replacement personal MCP bearer token. The wizard hides the token while typing. Use the personal ForMesh3D MCP token, not the server-internal `P3D_API_KEY`.

## The bridge exits before STDIO startup

Run `fm3d --setup` to verify the saved endpoint and token. A successful setup performs MCP initialization and remote `tools/list` discovery. Environment variables `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN`, when set, override saved values.

## Native compilation is skipped

Install GCC or Clang and rerun `fm3d --setup`. The standalone build is an optimization; the Python launcher remains usable if the native compiler is unavailable or Nuitka fails to build the current environment.

## A remote tool call times out

The remote operation may already have been accepted. Check the ForMesh3D job/workspace before retrying. The bridge does not automatically replay uncertain tool calls.

## MCP client cannot find the command

Verify that the uv tool bin directory is on the MCP host's `PATH`, usually `~/.local/bin`. Use the absolute path to the compiled executable shown at the end of setup when the client has a restricted environment.
