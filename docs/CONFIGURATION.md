# Configuration

## First-time setup

Install the bridge, then run:

```bash
fm3d --setup
```

The wizard asks for the remote ForMesh3D MCP endpoint and personal bearer token. It validates the connection before saving the configuration.

A typical remote endpoint looks like:

```text
https://your-server.example.com/mcp
```

Plain HTTP is accepted only for loopback development endpoints such as `http://127.0.0.1:7842/mcp`.

The bridge does not require a GitHub token. The GitHub repository is public, so the installer can download the source without GitHub authentication. A personal ForMesh3D MCP bearer token is still required to authenticate with your remote server.

## Credential storage

The primary persistent configuration file is:

```text
~/.config/formesh3d/.env
```

On POSIX systems, the configuration directory and file are restricted to the current user where supported. The expected permissions are `0700` for the directory and `0600` for the file.

The file stores the remote endpoint and personal bearer token. Do not commit it or share it.

For compatibility with older installations, the bridge retains lookup support for OS keyring entries and the legacy token file. New setup writes the `.env` configuration.

### Resolution order

1. Process environment: `FORMESH_MCP_URL` and `FORMESH_MCP_TOKEN`.
2. The current `~/.config/formesh3d/.env` file.
3. Legacy OS keyring entry.
4. Legacy `~/.config/formesh3d/token` file.

Environment variables override saved values. The bridge never requests or stores the backend-internal `P3D_API_KEY`.

For non-interactive deployments, inject the variables through the process manager or secret manager:

```bash
export FORMESH_MCP_URL="https://your-server.example.com/mcp"
export FORMESH_MCP_TOKEN="<your-personal-mcp-token>"
fm3d --status
```

Do not put a real token in shell history, source control, MCP client JSON, screenshots, or support requests.

## CLI configuration commands

| Command | Purpose |
|---|---|
| `fm3d --setup` | Run the interactive setup wizard |
| `fm3d --setup --endpoint URL --agent NAME` | Configure endpoint and register an agent |
| `fm3d --setup --endpoint URL --token TOKEN --agent NAME` | Configure without prompts |
| `fm3d --endpoint URL --token TOKEN` | Update the saved endpoint and token |
| `fm3d --status` | Show configuration status |
| `fm3d --agent NAME` | Register the bridge in an MCP client |

The non-interactive setup accepts the token as a command argument. Be aware that command arguments may be visible to other local processes or recorded by shell history. Prefer the interactive wizard or environment-based secret injection where possible.

## Runtime environment variables

| Variable | Purpose |
|---|---|
| `FORMESH_MCP_URL` | Remote Streamable HTTP MCP endpoint |
| `FORMESH_MCP_TOKEN` | Personal remote MCP bearer token |
| `FORMESH_MCP_UPLOAD_TIMEOUT` | Direct upload timeout in seconds; default 1800, maximum 7200 |
| `FORMESH_MCP_MAX_CONCURRENT_CALLS` | Maximum concurrent remote tool calls |
| `FORMESH_MCP_LOG_LEVEL` | Diagnostic log level |

The bridge also enforces local payload limits. Defaults and supported environment options are defined by the current source configuration. Refer to the configuration implementation before relying on undocumented overrides.

## MCP client configuration

Agent registration is available for OpenCode, Claude Code, Claude Desktop, Cursor, Antigravity, Windsurf, and Gemini CLI.

The preferred setup is to register the local command only:

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d"
    }
  }
}
```

The bridge resolves credentials at runtime, so do not put the bearer token in the client configuration.

The registration helper merges the entry into the existing client configuration, writes a backup, and applies owner-only permissions where supported. Client config formats and locations can vary by client version. See [Examples](../examples/EXAMPLES.md).

## Reverse proxy requirements

For remote image and mesh uploads, the HTTPS reverse proxy must:

- Route `/mcp` to the ForMesh3D MCP endpoint.
- Route `/upload` (the authenticated MCP transfer route) to the MCP server on the same public origin.
- Route `/api/v1/file-upload/direct/` to the backend FastAPI application if a remote server uses the metadata-ticket upload contract.
- Allow request bodies up to at least 200 MiB.
- Use a timeout suitable for large file uploads.
- Preserve the Authorization headers required by the route.

For Nginx, a starting point for the upload location is:

```nginx
client_max_body_size 200m;
proxy_request_buffering off;
```

Apply these directives to the relevant API location and verify the complete proxy configuration for your deployment.

The bridge's download adapter also requests the authenticated MCP proxy route:

```text
/api/v1/file-upload/download/<file_id>
```

That route requires the personal MCP Bearer token and streams from the backend using the server-side backend credential. The bridge sends the personal token when streaming from the configured MCP origin. For generated baked maps and engine export packages, fetch the authenticated relative routes returned by `get_baked_map_route` and `export_engine_package` from the same MCP origin with the same Bearer token.

## File transfer limits

| Transfer | Limit |
|---|---:|
| Image upload | 50 MiB |
| Mesh upload | 200 MiB |
| Asset download | 2 GiB |

Supported image formats are PNG, JPEG, WebP, BMP, TIFF, and TGA.

Supported mesh formats are GLB, OBJ, FBX, PLY, STL, GLTF, and USDZ.

Uploads and downloads stream in 8 MiB chunks. Downloads require exact backend file-size and SHA-256 metadata, verify the streamed bytes, and never overwrite an existing local destination.
