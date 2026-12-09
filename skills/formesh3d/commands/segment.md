---
name: formesh3d-segment
description: Segment mesh into semantic parts
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: model
    description: Model ID: partfield_segmentation
    required: false
  - name: num_parts
    description: Number of parts 2-32 (default: 8)
    required: false
  - name: method
    description: Method: semantic, agglomerative (default: semantic)
    required: false
---

# Agent Instructions - formesh3d-segment

## Step 1: Ask for mesh file
"Please provide the mesh file path."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="mesh_segmentation"`. Select `partfield_segmentation` (8GB VRAM required).

## Step 3: Check weights & call segment_mesh_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available