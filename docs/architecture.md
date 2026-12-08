# Architecture

## Purpose

This repository provides a local STDIO MCP server that forwards tools exposed by the user's existing ForMesh3D remote MCP endpoint. It owns transport adaptation only.

## Request path

1. An MCP host starts the local formesh3d-mcp executable and communicates over STDIO.
2. The local server connects to the configured remote endpoint over Streamable HTTP with the user's personal Bearer token.
3. tools/list discovers and caches the live remote tool catalog, following remote pagination.
4. tools/call forwards the original tool name and JSON arguments to the remote server.
5. The local server returns the remote content and structured result without flattening it to text.

## Boundaries

The bridge must not implement ForMesh3D business logic, access its database/filesystem, run models, load CUDA/PyTorch, or create another job scheduler. The remote server remains authoritative for tools, schemas, validation, workspaces, jobs, persistence and GPU execution.

## Compatibility

The current upstream bridge target is the official MCP Python SDK 2.x. SDK client auto-negotiation supports the remote server's older handshake-era protocol and current protocol versions. The remote tool/result models are revalidated locally. Unsupported fields fail visibly instead of being silently discarded. Legacy tool results without resultType are normalized to complete.

## Lifecycle and reliability

One remote client, HTTP connection pool and local STDIO server live for the process lifetime. Catalog refresh uses a bounded cache. Tool calls can run concurrently up to a configured limit. A remote call is never automatically replayed after a timeout or ambiguous disconnect because a mutating operation may already have been accepted.

STDOUT is reserved for MCP protocol data. Diagnostics go to STDERR.
