---
name: formesh3d-generate
description: Generate 3D mesh from image with smart parameter selection
arguments:
  - name: image_file
    description: Path to input image file
    required: true
  - name: model
    description: Model ID (auto-selected by VRAM if omitted)
    required: false
  - name: retopo
    description: Add quad retopology? (default: false)
    required: false
  - name: texture
    description: Add PBR texturing? (default: false)
    required: false
  - name: rig
    description: Add auto-rigging? (default: false)
    required: false
  - name: refine
    description: Add hi-res refinement? (default: false)
    required: false
  - name: polycount
    description: Target triangle count (default: model default 50000)
    required: false
---

# Agent Instructions - formesh3d-generate

## Step 1: Ask for image
"Please provide the input image file path or base64 data."

## Step 2: Check VRAM
Call `list_models` with `feature="image_to_3d"`. For each model, call `get_model_parameters` to check `vram_requirement`.

## Step 3: Select model (VRAM-based)
- VRAM ≥ 10GB → `hunyuan3d_shape_v21_image_to_3d` (HY 2.1)
- VRAM ≥ 6GB → `hunyuan3d_dit_v2_mini_turbo_image_to_3d` (HY 2.0 Mini) or `triposr_image_to_3d` (TripoSR)
- VRAM < 6GB → Warn: "Insufficient VRAM for available models"

## Step 4: Check weights
If `weights_available` is false → Warn: "Model weights not installed; generation will fail."

## Step 5: Ask post-processing (one at a time)
- "Need clean quad topology for game engine? (retopo)"
- "Need PBR textures? (texture)"
- "Need auto-rigging for animation? (rig)"
- "Need hi-res refinement? (refine)"

## Step 6: Call generate_mesh_tool
Pass all collected parameters. Return file_id, download_url, thumbnail_url.

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available before suggesting model
- ALWAYS clamp polycount to model's [min_polycount, max_polycount]
- IF weights_missing → WARN "Model weights not installed; generation will fail"
- Returns: {file_id, download_url, thumbnail_url, mime_type, metadata, job_id, warnings}