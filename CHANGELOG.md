# Changelog

## 0.1.0 — Production-ready STDIO bridge

- Added a local STDIO MCP server (`fm3d` / `formesh3d`) that dynamically proxies all tools from the configured ForMesh3D Streamable HTTP `/mcp` endpoint.
- Aligned transport and payload limits with ForMesh3D's FastMCP 3.4.x server: raised default `max_result_bytes` and `max_sse_event_size` to 32 MiB so 5 MiB thumbnails (`get_asset_thumbnail`) and 10 MiB downloads (`download_asset`) succeed without hitting the MCP SDK 1 MiB SSE cap.
- Hardened remote client security and concurrency: disabled cross-origin HTTP redirects (`follow_redirects=False`), added an explicit `SessionState` FSM with `asyncio.Lock` around reconnects, added stampede-safe tool catalog refreshes, and surfaced actionable secret-free diagnostics for ForMesh3D's hidden HTTP 404 auth responses.
- Hardened CLI setup and configuration: rejected control characters in tokens, skipped local `config.json` reads when `FORMESH_MCP_URL` is set, gated Linux-only `secretstorage` flags in Nuitka builds, and fixed native launcher ownership detection on re-setup.
- Added unit tests for `RemoteMCPClient` and integration compatibility tests covering all 19 ForMesh3D remote MCP tools.
- Added documentation, host examples, MIT licensing, public-release `install.sh`, and GitHub Actions CI.
