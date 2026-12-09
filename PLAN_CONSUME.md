# PLAN_CONSUME: Agent-First Bridge Updates (Consuming Repo)

**Repo**: `ForMesh3D-mcp/`  
**Purpose**: Consume composite MCP tools exposed by `mcp/formesh-mcp` via STDIO bridge

---

## 1. No New Bridge Code Needed

The composite tools (`generate_mesh`, `texture_mesh`, `auto_rig_mesh`, etc.) are implemented in the **MCP server** (`ForMesh3D/mcp/formesh-mcp/`) and exposed at the `/mcp` endpoint. The bridge (`fm3d`) simply forwards MCP calls — no new bridge code required.

### What works automatically:
- `fm3d` starts STDIO bridge → connects to MCP server
- Agent calls `generate_mesh` via MCP → bridge forwards to MCP server → server executes composite logic → returns result
- All polling, workflow building, validation happens server-side

---

## 2. Installer Updates (`install.sh`)

### Skills Copy (already implemented)
```bash
# In fetch_source() - already done
if [[ -d "$SRC_DIR/skills" ]]; then
    cp -r "$SRC_DIR/skills" "${HOME}/.local/share/formesh3d/" 2>/dev/null || true
fi
```

### Agent Cheat Sheet (already printed after install)
```bash
# Already prints:
fm3d --setup --endpoint URL --token TOKEN --agent NAME
fm3d --install-skills --agent NAME
# Add new composite tool examples:
fm3d --status  # Check config
# Agent then calls composite tools via MCP client
```

---

## 3. Skills Installation (Already Working)

```bash
# Installs to agent directories:
fm3d --install-skills --agent opencode   # ~/.config/opencode/skill/formesh3d/, ~/.config/opencode/command/
fm3d --install-skills --agent claude     # ~/.claude/skills/formesh3d/, ~/.claude/commands/
# ... other agents
```

### New Skill Commands Added (from exposing repo):
```
~/.config/opencode/command/
├── generate.md      # formesh3d-generate
├── texture.md       # formesh3d-texture
├── rig.md           # formesh3d-rig
├── retopo.md        # formesh3d-retopo
├── refine.md        # formesh3d-refine
├── unwrap.md        # formesh3d-unwrap
├── segment.md       # formesh3d-segment
├── motion.md        # formesh3d-motion
├── status.md        # existing
├── setup.md         # existing
└── rotate-token.md  # existing
```

---

## 4. Agent Workflow (No Code Changes)

### For OpenCode Agent:
```bash
# 1. Install
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# 2. Configure + register
fm3d --setup --endpoint http://127.0.0.1:8765/mcp --token <token> --agent opencode

# 3. Install skills
fm3d --install-skills --agent opencode

# 4. Use via slash command
/formesh3d-generate
# Agent asks: image file, model (auto), retopo?, texture?, rig?, refine?, polycount?
# Agent calls generate_mesh composite tool
# Returns file_id, download_url, thumbnail_url
```

### For Claude Code Agent:
```bash
# 1. Install
curl -fsSL https://raw.githubusercontent.com/Silentzx2/ForMesh3D-mcp/main/install.sh | bash

# 2. Configure + register
fm3d --setup --endpoint http://127.0.0.1:8765/mcp --token <token> --agent claude

# 3. Install skills
fm3d --install-skills --agent claude

# 4. Use via slash command
/formesh3d-generate
# Same flow
```

### For Cursor Agent:
```bash
fm3d --setup --endpoint http://127.0.0.1:8765/mcp --token <token> --agent cursor
fm3d --install-skills --agent cursor
# Use /formesh3d-generate in Cursor chat
```

---

## 5. Agent-Side Usage (MCP Client)

### Python MCP Client Example:
```python
from mcp import Client
from mcp.client.stdio import StdioServerParameters

server = StdioServerParameters(command='fm3d', args=[], env={})
async with Client(server) as client:
    # Agent calls composite tool directly
    result = await client.call_tool('generate_mesh', {
        'workspace_id': 'my_ws',
        'image_file_id': 'ast_123...',
        'model_id': 'hunyuan3d_shape_v21_image_to_3d',
        'retopo': True,
        'texture': True,
        'rig': False,
        'refine': False,
        'polycount': 50000,
    })
    # Returns: file_id, download_url, thumbnail_url, mime_type, metadata, job_id
    print(f"Generated: {result['download_url']}")
```

### OpenCode Slash Command:
```
/formesh3d-generate image_file=@chair.png retopo=true texture=true
# Agent handles: upload_image → generate_mesh → returns result
```

---

## 6. README.md Updates (Bridge Repo)

Add to `README.md`:

```markdown
## Composite Agent Tools (v1.1.0+)

These tools wrap multi-step workflows into single agent calls:

| Tool | Description | Key Parameters |
|---|---|---|
| `generate_mesh` | Image-to-3D with optional retopo/texture/rig/refine | `workspace_id`, `image_file_id`, `model_id?`, `retopo?`, `texture?`, `rig?`, `refine?`, `polycount?` |
| `texture_mesh` | PBR texture painting | `workspace_id`, `mesh_file_id`, `image_file_id?`, `model_id?`, `material_style?`, `resolution?` |
| `auto_rig_mesh` | Auto-rigging (skeleton + skinning) | `workspace_id`, `mesh_file_id`, `model_id?`, `target_polycount?` |
| `retopologize_mesh` | Quad-dominant retopology | `workspace_id`, `mesh_file_id`, `target_polycount?`, `quad_ratio?` |
| `refine_mesh` | Hi-res geometry refinement | `workspace_id`, `mesh_file_id`, `image_file_id`, `resolution?` |
| `unwrap_uv` | UV unwrapping | `workspace_id`, `mesh_file_id`, `distortion_threshold?` |
| `segment_mesh` | Semantic segmentation | `workspace_id`, `mesh_file_id`, `num_parts?`, `method?` |
| `generate_motion` | Motion synthesis from text | `workspace_id`, `prompt`, `duration?`, `checkpoint?` |

### Agent Decision Logic (Auto-Handled)

The agent (OpenCode, Claude, Cursor, etc.) will:
1. **Check VRAM** → select optimal model (HY 2.1 for 10GB+, HY 2.0 Mini for 6GB+)
2. **Validate weights** → warn if model weights not installed
3. **Ask post-processing** → retopo? texture? rig? refine?
4. **Clamp polycount** → within model's [min, max] range
5. **Call composite tool** → handles workflow build + poll + download
6. **Return** → file_id, download_url, thumbnail_url, metadata

### Example Agent Interaction

```
User: "Generate a 3D chair from this image"
Agent: *uploads image* → "Need clean quad topology for game engine? (retopo)"
User: "Yes"
Agent: *calls generate_mesh with retopo=true* → returns .glb file
```

---

## 7. Checklist (Bridge Repo)

- [ ] No code changes needed (composite tools in MCP server)
- [ ] Skills install works: `fm3d --install-skills --agent NAME`
- [ ] Agent cheat sheet includes composite tool examples
- [ ] README updated with composite tool table
- [ ] Multi-agent test: OpenCode + Claude + Cursor all work
- [ ] Push bridge repo when exposing repo ready