# Configuration and security

All configuration is supplied by the MCP host as process environment variables. The package does not read arbitrary .env files and does not persist credentials.

| Variable | Required | Default |
|---|---:|---:|
| FORMESH_MCP_URL | Yes | — |
| FORMESH_MCP_TOKEN | Yes | — |
| FORMESH_MCP_CONNECT_TIMEOUT | No | 30 seconds |
| FORMESH_MCP_READ_TIMEOUT | No | 300 seconds |
| FORMESH_MCP_TOOL_CACHE_TTL | No | 30 seconds |
| FORMESH_MCP_MAX_CONCURRENT_CALLS | No | 8 |
| FORMESH_MCP_MAX_ARGUMENT_BYTES | No | 4 MiB |
| FORMESH_MCP_MAX_RESULT_BYTES | No | 20 MiB |
| FORMESH_MCP_LOG_LEVEL | No | WARNING |

FORMESH_MCP_URL must include the remote MCP path, normally /mcp. HTTPS is required for non-loopback hosts; plain HTTP is accepted only for localhost/loopback development. URL credentials, query parameters and fragments are rejected.

FORMESH_MCP_TOKEN is a ForMesh3D personal MCP token (minimum 32 characters). It is sent only as an Authorization Bearer header. Never configure the backend-internal P3D_API_KEY as the remote token.

The bridge does not forward Authorization across cross-origin redirects. TLS verification stays enabled. The token is excluded from configuration representations and never included in error messages. Do not put secrets in shared project configuration or commit them.

The package itself has no local authentication server, token database, user system or token management UI.
