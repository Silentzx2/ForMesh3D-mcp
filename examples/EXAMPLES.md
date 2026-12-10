# MCP Client Examples

These examples launch the locally configured `fm3d` bridge. Run `fm3d --setup` once in the same OS user account first; the bearer token is retrieved from the operating-system keyring and is not embedded in these JSON files.

Client config formats can change. Check the current documentation for your MCP host before copying an example.

## Files

| File | Target |
|---|---|
| `claude-code-mcp.json` | Claude Code (`~/.claude.json`) |
| `cursor-mcp.json` | Cursor (`~/.cursor/mcp.json`) |
| `vscode-copilot-mcp.json` | VS Code / GitHub Copilot (MCP config file) |

## Usage

### Claude Code

```bash
# Option 1: Use the CLI helper (recommended)
fm3d --agent claude

# Option 2: Manual merge
cat examples/claude-code-mcp.json
# Merge the "mcpServers.formesh3d" object into ~/.claude.json
```

### Cursor

```bash
# Option 1: Use the CLI helper
fm3d --agent cursor

# Option 2: Manual
cat examples/cursor-mcp.json
# Merge into ~/.cursor/mcp.json
```

### VS Code / GitHub Copilot

```bash
cat examples/vscode-copilot-mcp.json
# Merge into the supported MCP configuration file
# (check current VS Code MCP docs for the exact path)
```

## Minimal config

All examples use the minimal form — just the command `fm3d`. The bridge reads its endpoint and token from the secure local config at runtime.

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d"
    }
  }
}
```

## Environment overrides (advanced)

For managed deployments where the bridge runs in a restricted environment without access to the user's keyring:

```json
{
  "mcpServers": {
    "formesh3d": {
      "command": "fm3d",
      "env": {
        "FORMESH_MCP_URL": "https://your-host/mcp",
        "FORMESH_MCP_TOKEN": "<token-from-deployment-secrets>"
      }
    }
  }
}
```

**Never commit tokens to version control.** Use your deployment platform's secret injection.