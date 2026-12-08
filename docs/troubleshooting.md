# Troubleshooting

## Missing configuration

Set both FORMESH_MCP_URL and FORMESH_MCP_TOKEN in the MCP host's process environment. The token must be at least 32 characters. The endpoint should include /mcp.

## Authentication or connection failure

Check that the remote endpoint is reachable over HTTPS and that the token is current. The server's header MCP manager rotates the personal token; after rotation, update the local MCP host environment. The bridge deliberately does not print credentials or raw transport error text.

## Tool list is empty or stale

The bridge queries the remote tool catalog during startup and caches it for 30 seconds by default. Restart the local server or wait for the cache to expire after changing the remote tool catalog.

## A call reports that its execution status may be unknown

The network can fail after the remote server accepted a mutating call. The bridge does not replay tool calls automatically. Check the corresponding job/workspace in ForMesh3D before retrying.

## Install fails for this repository

The repository is private by default. Use a GitHub token with repository Contents: read permission as GH_TOKEN when running the authenticated installer command in the README. Making the repository public is a separate visibility decision.
