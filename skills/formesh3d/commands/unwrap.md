---
name: formesh3d-unwrap
description: UV unwrapping on existing mesh
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: model
    description: Model ID: partuv_uv_unwrapping
    required: false
  - name: distortion_threshold
    description: Distortion threshold 1.0-3.0 (default: 1.25)
    required: false
  - name: pack_method
    description: Pack method: blender, auto, xatlas (default: blender)
    required: false
---

# Agent Instructions - formesh3d-unwrap

## Step 1: Ask for mesh file
"Please provide the mesh file path."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="uv_unwrapping"`. Select `partuv_uv_unwrapping` (7GB VRAM required).

## Step 3: Check weights & call unwrap_uv_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available