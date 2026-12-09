---
name: formesh3d-rig
description: Auto-rig mesh (skeleton + skinning weights)
arguments:
  - name: mesh_file
    description: Path to mesh file
    required: true
  - name: model
    description: Rig model ID: skintokens_auto_rigging or unirig_auto_rigging
    required: false
  - name: faces_target_count
    description: Target face count for UniRig
    required: false
---

# Agent Instructions - formesh3d-rig

## Step 1: Ask for mesh file
"Please provide the mesh file path."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="auto_rig"`:
- VRAM ≥ 14GB → `skintokens_auto_rigging`
- VRAM ≥ 8GB → `unirig_auto_rigging`
- VRAM < 8GB → Warn

## Step 3: Check weights & call auto_rig_mesh_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available