# Troubleshooting

This guide covers common installation, setup, connection, and file-transfer issues.

## Installation command is not found

Check whether the uv tool binary directory is included in your PATH:

```bash
uv tool dir --bin
command -v fm3d
```

If the installer reports that the binary directory is missing from PATH, add the displayed directory to your shell profile and open a new terminal.

Run the installer again to update or repair the installation:

```bash
bash install.sh update
```

## Setup cannot connect to the server

Check the configured endpoint:

```bash
fm3d --status
```

Confirm that:

1. The URL points to the remote MCP endpoint, usually ending in `/mcp`.
2. The server is reachable from the machine running the bridge.
3. Remote endpoints use HTTPS.
4. The ForMesh3D server has MCP access enabled.
5. The personal bearer token is valid and has not been rotated or revoked.

Run setup again after correcting the endpoint or token:

```bash
fm3d --setup
```

A GitHub token is not required to install this public repository. The ForMesh3D server's personal MCP token is required for remote authentication.

## Authentication failure

The bridge uses the personal MCP bearer token issued by the ForMesh3D server. It does not use a GitHub token or the backend-internal `P3D_API_KEY`.

Verify the credential source:

```bash
fm3d --status
```

For a managed process, verify the environment variables are set in the environment inherited by the MCP host:

```text
FORMESH_MCP_URL
FORMESH_MCP_TOKEN
```

If the token was rotated, rerun `fm3d --setup` with the new token. Do not paste the token into an issue or chat.

## MCP client does not show ForMesh3D tools

Confirm the bridge can start and connect from a terminal:

```bash
fm3d
```

Then restart the MCP client after adding or registering the server. Check that the client's configured command resolves to the installed `fm3d` executable and that the client runs under the same OS user that completed setup.

For manual configuration, use the minimal STDIO entry:

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d"
    }
  }
}
```

Client configuration schemas differ. Confirm the expected key names for your MCP host and version.

## Remote endpoint uses plain HTTP

Non-loopback endpoints must use HTTPS. Plain HTTP is accepted only for local loopback development addresses such as:

- `localhost`
- `127.0.0.1`
- `::1`

Use a trusted TLS reverse proxy for remote deployments.

## Remote tool catalog cannot be parsed

The remote server returned an MCP tool schema or result that the installed MCP SDK could not validate.

Update the bridge:

```bash
fm3d --update
```

If the issue persists, compare the installed MCP SDK compatibility range in `pyproject.toml` with the server's MCP implementation. Include the sanitized error and server version in a bug report. Do not attach tokens or private endpoint credentials.

## Upload fails for a remote server

A local path is meaningful only on the machine where the file exists. The bridge does not send a local file path to a remote backend that cannot access the same filesystem.

For remote deployments, verify that the server exposes the streamed upload route and that the reverse proxy routes:

```text
/upload
```

to the MCP server origin, or `/api/v1/file-upload/direct/` to the backend when a server uses the metadata-ticket contract.

Check that the proxy allows request bodies up to 200 MiB and has an adequate upload timeout. For Nginx, review `client_max_body_size` and request buffering for the upload location.

If an upload times out or the connection drops, its final backend status may be unknown. Check the target workspace before trying again. The bridge does not automatically replay uploads.

## Upload reports an unsupported file

The local adapter accepts these file extensions:

- Images: PNG, JPEG, WebP, BMP, TIFF, TGA.
- Meshes: GLB, OBJ, FBX, PLY, STL, GLTF, USDZ.

The documented backend limits are 50 MiB for images and 200 MiB for meshes. Reduce or convert the file when it exceeds the accepted type or size.

The local file must exist, be readable, and be non-empty.

## Download fails integrity validation

The backend must return valid file-size metadata and a 64-character lowercase SHA-256 digest. The bridge verifies both before publishing the file.

Check that the backend download route is reachable through the same trusted HTTPS origin as the MCP endpoint:

```text
/api/v1/file-upload/download/<file_id>
```

The bridge rejects an invalid route, missing integrity metadata, mismatched byte count, or mismatched digest.

The bridge does not overwrite an existing destination. Choose another filename or move the existing file first. The destination's parent directory must already exist.

A failed download removes its incomplete temporary file.

## Agent registration did not update client configuration

The registration helper merges the entry into the existing JSON and creates a backup.

Check that:

1. The client configuration file contains valid JSON.
2. The current OS user can write to the configuration directory.
3. The configured path matches the MCP client and installation type.
4. The client has been restarted after configuration changes.

Restore the generated backup if the client configuration needs to be rolled back.

## Enable diagnostic logging

For one process:

```bash
FORMESH_MCP_LOG_LEVEL=DEBUG fm3d
```

Or export the variable in the environment used to launch the MCP client.

Diagnostics are written to STDERR. STDOUT is reserved for MCP protocol traffic.
