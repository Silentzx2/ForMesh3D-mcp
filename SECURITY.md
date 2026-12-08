# Security policy

## Reporting

Please report security issues privately to the repository owner rather than opening a public issue with exploit details.

## Credential handling

The bridge accepts only the ForMesh3D personal MCP Bearer token through FORMESH_MCP_TOKEN. It does not request or forward backend-internal credentials. The token is excluded from dataclass representations and technical exceptions are reduced to safe error categories.

Use HTTPS for remote endpoints. Plain HTTP is accepted only for loopback development. Do not disable TLS verification or place credentials in URLs, query parameters, logs, shared examples or version control.

## Request safety

The bridge applies bounded connection/read timeouts, a bounded tool catalog, a bounded local call concurrency limit, and configurable JSON argument/result limits. It never automatically retries a tool call after an uncertain disconnect/timeout. A remote operation may already have been accepted; check its ForMesh3D job/workspace before retrying.
