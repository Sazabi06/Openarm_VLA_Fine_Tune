#!/usr/bin/env python3
"""
Diagnostic: feed the model a KNOWN training frame (state + images from episode 0)
and compare the predicted action to the ground-truth next action from training.

This definitively tests whether the model is producing correct outputs.

Usage (conda gr00t env):
    python3 diagnose_model.py --checkpoint ~/gr00t_checkpoints/checkpoint-2000
    python3 diagnose_model.py --checkpoint ~/gr00t_checkpoints/checkpoint-1000 --frame 300
"""

import argparse
import csv
import json
import os
import sys
import time

# HuggingFace token for gated model access (nvidia/Cosmos-Reason2-2B).
# Set it in your environment before running (do NOT hardcode): export HF_TOKEN=hf_xxx
# huggingface_hub reads HF_TOKEN from the environment automatically.

import cv2
import numpy as np

# ── Parse arguments ──
parser = argparse.ArgumentParser(description="GR00T Model Diagnostic")
parser.add_argument("--checkpoint", type=str,
    default=os.path.expanduser("~/gr00t_checkpoints/checkpoint-1000"),
    help="Path to model checkpoint directory")
parser.add_argument("--frame", type=int, default=150,
    help="Test frame index (default: 150, where motion starts)")
parser.add_argument("--episode-dir", type=str,
    default=os.path.expanduser("~/lerobot_data/episode_0000"),
    help="Path to training episode data")
parser.add_argument("--instruction", type=str, default="Pick up the bottle",
    help="Language instruction to pass to the model")
args = parser.parse_args()

# ── Load training data (episode 0) ──
EP_DIR = args.episode_dir
CSV_PATH = f"{EP_DIR}/joints.csv"
HEAD_DIR = f"{EP_DIR}/head_cam"
WRIST_DIR = f"{EP_DIR}/wrist_cam"

print("=" * 60)
print("  GR00T Model Diagnostic")
print("=" * 60)
print(f"  Checkpoint: {args.checkpoint}")
print(f"  Frame:      {args.frame}")

# Read joints
print("\n📂 Loading training data...")
frames = []
with open(CSV_PATH, "r") as f:
    reader = csv.DictReader(f)
    for row in reader:
        joints = [float(row[f"pos_{i}"]) for i in range(7)]
        gripper = float(row["pos_7"])
        frames.append((joints, gripper))

print(f"  Loaded {len(frames)} frames")

# Use specified test frame
TEST_FRAME = args.frame
GT_FRAME = TEST_FRAME + 1
if GT_FRAME >= len(frames):
    print(f"  ❌ Frame {GT_FRAME} out of range (max {len(frames)-1})")
    sys.exit(1)

print(f"  Frame {TEST_FRAME} joints: {[f'{v:.4f}' for v in frames[TEST_FRAME][0]]}")
print(f"  Frame {GT_FRAME} joints: {[f'{v:.4f}' for v in frames[GT_FRAME][0]]}")

# Compute ground-truth relative delta
gt_delta = [frames[GT_FRAME][0][i] - frames[TEST_FRAME][0][i] for i in range(7)]
print(f"  Ground truth Δ (frame {GT_FRAME} - frame {TEST_FRAME}): {[f'{v:+.6f}' for v in gt_delta]}")

# Load images
head_files = sorted(os.listdir(HEAD_DIR))
wrist_files = sorted(os.listdir(WRIST_DIR))
print(f"  Head cam frames: {len(head_files)}")
print(f"  Wrist cam frames: {len(wrist_files)}")

head_img = cv2.imread(f"{HEAD_DIR}/{head_files[TEST_FRAME]}")
wrist_img = cv2.imread(f"{WRIST_DIR}/{wrist_files[TEST_FRAME]}")
print(f"  Head image shape: {head_img.shape}, dtype: {head_img.dtype}")
print(f"  Wrist image shape: {wrist_img.shape}, dtype: {wrist_img.dtype}")

# Convert BGR→RGB (cv2 loads as BGR, but model expects RGB)
head_rgb = cv2.cvtColor(head_img, cv2.COLOR_BGR2RGB)
wrist_rgb = cv2.cvtColor(wrist_img, cv2.COLOR_BGR2RGB)

# ── Load model ──
print(f"\n🤖 Loading GR00T model from {args.checkpoint}...")
import torch
use_cuda = torch.cuda.is_available()
try:
    if use_cuda:
        torch.zeros(1).cuda()  # test if CUDA actually works
except Exception:
    use_cuda = False

if use_cuda:
    print("  Using CUDA")
    device = "cuda"
else:
    print("  CUDA not available, using CPU (slower but works)")
    device = "cpu"
    # Patch flash_attention_2 → eager for CPU
    import json, os
    cfg_path = os.path.join(args.checkpoint, "config.json")
    with open(cfg_path) as f:
        cfg = json.load(f)
    # Patch all attn implementations to eager
    def patch_attn(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if k == "_attn_implementation" and v == "flash_attention_2":
                    d[k] = "eager"
                elif isinstance(v, dict):
                    patch_attn(v)
    patch_attn(cfg)
    cfg_bak = cfg_path + ".bak"
    if not os.path.exists(cfg_bak):
        import shutil; shutil.copy2(cfg_path, cfg_bak)
    with open(cfg_path, "w") as f:
        json.dump(cfg, f, indent=2)
    print("  Patched config.json: flash_attention_2 → eager")

from gr00t.policy.gr00t_policy import Gr00tPolicy
policy = Gr00tPolicy(
    model_path=args.checkpoint,
    embodiment_tag="new_embodiment",
    device=device,
)
print("  Model loaded!")

# ── Build observation (same format as gr00t_inference.py) ──
state_joints = frames[TEST_FRAME][0][:7]  # [J1, J2, J3, J4, J5, J6, J7]
state_gripper = frames[TEST_FRAME][1]

observation = {
    "video": {
        "front": head_rgb[np.newaxis, np.newaxis],   # (1,1,H,W,3) uint8
        "wrist": wrist_rgb[np.newaxis, np.newaxis],  # (1,1,H,W,3) uint8
    },
    "state": {
        "single_arm": np.array(
            [state_joints], dtype=np.float32
        )[np.newaxis],  # (1,1,7)
        "gripper": np.array(
            [[[state_gripper]]], dtype=np.float32
        ),  # (1,1,1)
    },
    "language": {
        "annotation.human.task_description": [[args.instruction]],
    },
}

print(f"\n📊 Input state (frame {TEST_FRAME}):")
print(f"  single_arm: {[f'{v:+.4f}' for v in state_joints]}")
print(f"  gripper: {state_gripper:.4f}")

# ── Run inference ──
print("\n🔮 Running inference...")
t0 = time.time()
action, info = policy.get_action(observation)
t1 = time.time()

arm_abs = action["single_arm"][0]    # (16, 7) = [J1..J7] absolute positions
gripper_abs = action["gripper"][0]   # (16, 1) = gripper absolute position

print(f"  Inference time: {t1-t0:.2f}s")
print(f"  Action shape: arm={arm_abs.shape}, gripper={gripper_abs.shape}")

# ── Compare output vs ground truth ──
print("\n" + "=" * 60)
print("  RESULTS")
print("=" * 60)

pred_step0 = arm_abs[0]  # First predicted step
print(f"\n  Input state (frame {TEST_FRAME}):    [{' '.join(f'{v:+.4f}' for v in state_joints)}]")
print(f"  Model output (step 0):       [{' '.join(f'{v:+.4f}' for v in pred_step0)}]")
print(f"  Ground truth (frame {GT_FRAME}):  [{' '.join(f'{v:+.4f}' for v in frames[GT_FRAME][0])}]")

# Compute predicted delta from initial state
pred_delta = [float(pred_step0[i]) - state_joints[i] for i in range(7)]
print(f"\n  Predicted Δ:  [{' '.join(f'{v:+.6f}' for v in pred_delta)}]")
print(f"  GT Δ:         [{' '.join(f'{v:+.6f}' for v in gt_delta)}]")

# Compare magnitudes
print(f"\n  Per-joint analysis:")
print(f"  {'Joint':>6} | {'Input':>8} | {'Predicted':>10} | {'GT':>10} | {'Pred Δ':>10} | {'GT Δ':>10} | {'Status':>8}")
print(f"  {'-'*6} | {'-'*8} | {'-'*10} | {'-'*10} | {'-'*10} | {'-'*10} | {'-'*8}")

n_ok = 0
n_flip = 0
n_zero = 0
for j in range(7):
    inp = state_joints[j]
    pred = float(pred_step0[j])
    gt = frames[GT_FRAME][0][j]
    pd = pred_delta[j]
    gd = gt_delta[j]
    
    # Check if prediction sign matches ground truth
    if abs(gd) < 0.001:
        status = "~zero"
        n_zero += 1
    elif (pd > 0) == (gd > 0):
        status = "✅ OK"
        n_ok += 1
    else:
        status = "❌ FLIP"
        n_flip += 1
    
    print(f"  J{j+1:>4} | {inp:+8.4f} | {pred:+10.4f} | {gt:+10.4f} | {pd:+10.6f} | {gd:+10.6f} | {status}")

# Print all 16 steps for first 4 joints
print(f"\n  First 4 joints, all 16 predicted steps:")
print(f"  {'Step':>4} | {'J1':>8} | {'J2':>8} | {'J3':>8} | {'J4':>8}")
for step in range(16):
    vals = arm_abs[step]
    print(f"  {step:4d} | {vals[0]:+8.4f} | {vals[1]:+8.4f} | {vals[2]:+8.4f} | {vals[3]:+8.4f}")

# Summary
print("\n" + "=" * 60)
print(f"  SUMMARY: {n_ok} OK, {n_flip} FLIP, {n_zero} ~zero")
if n_flip == 0:
    print("  🎉 All active joints have correct direction!")
else:
    print(f"  ⚠️  {n_flip} joint(s) have sign flips — model needs more training")
print("=" * 60)
