---
name: formesh3d-motion
description: Generate motion from text prompt
arguments:
  - name: prompt
    description: Text prompt for motion generation
    required: true
  - name: model
    description: Model ID: ardy_motion_generation
    required: false
  - name: duration
    description: Duration in seconds
    required: false
  - name: checkpoint
    description: Checkpoint name
    required: false
---

# Agent Instructions - formesh3d-motion

## Step 1: Ask for prompt
"What motion do you want to generate? Describe it."

## Step 2: Check VRAM & select model
Call `list_models` with `feature="motion_generation"`. Select `ardy_motion_generation` (6GB VRAM required).

## Step 3: Check weights & call generate_motion_tool

# Strict Rules
- NEVER ask for token in chat
- ALWAYS check weights_available