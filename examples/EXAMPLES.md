# MCP Client Examples

These examples start the locally installed `fm3d` bridge as an STDIO MCP server.

Run setup once under the same operating-system user account that will run your MCP client:

```bash
fm3d --setup
```

The bridge reads its endpoint and personal bearer token from local configuration or process environment. Do not place a real token in these client configuration files.

Client configuration formats can change. Check the current documentation for your MCP host before copying an example.

## Available example files

| File | Client |
|---|---|
| `claude-code-mcp.json` | Claude Code |
| `cursor-mcp.json` | Cursor |
| `vscode-copilot-mcp.json` | VS Code / GitHub Copilot |

## Claude Code

Use the CLI helper:

```bash
fm3d --agent claude
```

Or merge the example entry from `claude-code-mcp.json` into the MCP server section of your Claude Code configuration.

You can also register it using the Claude CLI:

```bash
claude mcp add --transport stdio --scope user formesh3d -- fm3d
```

## Cursor

Use the registration helper:

```bash
fm3d --agent cursor
```

Or merge the content of `cursor-mcp.json` into `~/.cursor/mcp.json`.

## VS Code and GitHub Copilot

Merge the server entry from `vscode-copilot-mcp.json` into the MCP configuration supported by your VS Code version. Check the current [VS Code MCP configuration reference](https://code.visualstudio.com/docs/agents/reference/mcp-configuration) for the correct file location and schema.

## Other supported agents

The registration helper also supports:

```bash
fm3d --agent opencode
fm3d --agent claude-desktop
fm3d --agent antigravity
fm3d --agent windsurf
fm3d --agent gemini
```

The helper merges the bridge entry into the existing client configuration and keeps a backup. Restart the client after registration.

## Minimal STDIO configuration

The minimal configuration contains only the local command:

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d"
    }
  }
}
```

Some clients use a different top-level key or schema. Use the example matching your client.

## Environment overrides

For managed environments, provide the endpoint and token through the process environment or your secret manager:

```text
FORMESH_MCP_URL=https://your-server.example.com/mcp
FORMESH_MCP_TOKEN=<personal-mcp-token>
```

Do not commit the token or place it in a shared client configuration file.
