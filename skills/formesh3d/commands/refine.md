---
name: formesh3d-refine
description: Refine mesh geometry (image-conditioned)
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: image_file
    description: Reference image path
    required: true
  - name: model
    description: Model ID: hi3d_v10_mesh_refinement
    required: false
  - name: resolution
    description: Output resolution (default: 1024)
    required: false
  - name: num_inference_steps
    description: Inference steps (default: 25)
    required: false
---

# Agent Instructions - formesh3d-refine

## Step 1: Ask for mesh + image files
"Please provide the mesh file and reference image file paths."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="mesh_refinement"`. Select `hi3d_v10_mesh_refinement` (24GB VRAM required).

## Step 3: Check weights & call refine_mesh_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available
- Hi3D v1.0 requires 24GB VRAM - warn if insufficient