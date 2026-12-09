---
name: formesh3d-retopo
description: Retopologize mesh (quad-dominant remeshing)
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: model
    description: Model ID: triflow_retopology
    required: false
  - name: quad_ratio
    description: Quad ratio 0.0-1.0 (default: 0.95)
    required: false
  - name: target_polycount
    description: Target triangle count
    required: false
---

# Agent Instructions - formesh3d-retopo

## Step 1: Ask for mesh file
"Please provide the mesh file path."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="mesh_retopology"`. Select `triflow_retopology` (10GB VRAM required).

## Step 3: Check weights & call retopologize_mesh_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available