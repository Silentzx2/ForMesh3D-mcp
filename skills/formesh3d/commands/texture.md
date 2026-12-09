---
name: formesh3d-texture
description: Apply PBR texture to existing mesh
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: image_file
    description: Optional reference image path
    required: false
  - name: model
    description: Texture model ID (auto-selected by VRAM if omitted)
    required: false
  - name: material_style
    description: Material style: realistic, game, stylized, anime (default: realistic)
    required: false
  - name: resolution
    description: Texture resolution: 1024, 2048, 4096 (default: 2048)
    required: false
---

# Agent Instructions - formesh3d-texture

## Step 1: Ask for mesh file
"Please provide the mesh file path."

## Step 2: Ask for reference image (optional)
"Optional: provide a reference image for texturing."

## Step 3: Check VRAM & select model
Call `list_models` with `feature="image_mesh_painting"`. Select model based on VRAM:
- VRAM ≥ 12GB → `hunyuan3d_paint_v21_image_mesh_painting`
- VRAM ≥ 11GB → `hunyuan3d_v20_paint_image_mesh_painting`
- VRAM < 12GB → `triposr_image_mesh_painting`

## Step 4: Check weights
If `weights_available` is false → Warn and stop.

## Step 5: Call texture_mesh_tool
Return {file_id, download_url, thumbnail_url}.

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available before suggesting model