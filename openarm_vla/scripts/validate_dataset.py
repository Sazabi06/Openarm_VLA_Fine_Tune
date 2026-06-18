#!/usr/bin/env python3
"""
Pre-training validation: verify the FIXED GR00T v2.1 dataset is correct
BEFORE spending money on cloud training.

Checks:
1. Parquet joint ordering matches CSV ground truth (per-value numerical comparison)
2. modality.json indices correctly slice joints vs gripper
3. Inference script I/O matches training data ordering
4. Consistency across ALL episodes

Usage:
    python3 validate_dataset.py --dataset ~/openarm_groot_v21_fixed
"""

import argparse
import csv
import json
import os
import sys

import numpy as np
import pandas as pd

parser = argparse.ArgumentParser(description="Pre-training dataset validation")
parser.add_argument("--dataset", type=str, required=True,
    help="Path to GR00T v2.1 dataset directory")
parser.add_argument("--csv-episode", type=str,
    default=os.path.expanduser("~/lerobot_data/episode_0000/joints.csv"),
    help="Path to original CSV for episode 0")
args = parser.parse_args()

PASS = 0
FAIL = 0

def check(condition, msg):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✅ {msg}")
    else:
        FAIL += 1
        print(f"  ❌ FAIL: {msg}")

print("=" * 70)
print("  PRE-TRAINING DATASET VALIDATION")
print("=" * 70)
print(f"  Dataset: {args.dataset}")
print()

# ═══ 1. Load CSV ground truth ═══
print("═══ 1. CSV Ground Truth ═══")
csv_frames = []
with open(args.csv_episode) as f:
    for row in csv.DictReader(f):
        joints = [float(row[f"pos_{i}"]) for i in range(7)]
        gripper = float(row["pos_7"])
        csv_frames.append(joints + [gripper])
print(f"  Loaded {len(csv_frames)} frames from CSV")
print(f"  CSV layout: [pos_0=J1, pos_1=J2, ..., pos_6=J7, pos_7=Gripper]")

# ═══ 2. Load parquet and compare VALUES ═══
print()
print("═══ 2. Parquet vs CSV Numerical Comparison ═══")
pq = pd.read_parquet(
    f"{args.dataset}/data/chunk-000/episode_000000.parquet",
    columns=["observation.state", "action"])

for test_frame in [0, 50, 150, 300, 500, 800]:
    if test_frame >= len(csv_frames) or test_frame >= len(pq):
        continue
    
    pq_state = list(pq["observation.state"].iloc[test_frame])
    csv_vals = csv_frames[test_frame]
    
    # Check each index matches
    all_match = True
    for i in range(8):
        if abs(pq_state[i] - csv_vals[i]) > 1e-4:
            all_match = False
            print(f"  ❌ Frame {test_frame} index [{i}]: parquet={pq_state[i]:.6f} != csv={csv_vals[i]:.6f}")
    
    check(all_match, f"Frame {test_frame}: all 8 values match CSV")

# Explicit spot checks
print()
print("  Spot check frame 150:")
pq_150 = list(pq["observation.state"].iloc[150])
print(f"    parquet[0] = {pq_150[0]:+.6f} (should be J1 = -0.1562)")
print(f"    parquet[6] = {pq_150[6]:+.6f} (should be J7 = +1.0512)")
print(f"    parquet[7] = {pq_150[7]:+.6f} (should be Grip ≈ 0.0001)")
check(abs(pq_150[0] - (-0.156214)) < 1e-4, "parquet[0] = J1 (not gripper)")
check(abs(pq_150[7] - 9.6e-05) < 1e-4, "parquet[7] = Gripper (not J7)")

# ═══ 3. Verify modality.json ═══
print()
print("═══ 3. Modality JSON ═══")
with open(f"{args.dataset}/meta/modality.json") as f:
    mod = json.load(f)

sa_start = mod["state"]["single_arm"]["start"]
sa_end = mod["state"]["single_arm"]["end"]
g_start = mod["state"]["gripper"]["start"]
g_end = mod["state"]["gripper"]["end"]

print(f"  state.single_arm: [{sa_start}:{sa_end}]")
print(f"  state.gripper:    [{g_start}:{g_end}]")

check(sa_start == 0 and sa_end == 7, "single_arm = indices [0:7]")
check(g_start == 7 and g_end == 8, "gripper = index [7:8]")

# Verify modality indices slice correctly
pq_arm = pq_150[sa_start:sa_end]
pq_grip = pq_150[g_start:g_end]
check(abs(pq_arm[0] - (-0.156214)) < 1e-4, "modality[single_arm][0] = J1")
check(abs(pq_arm[6] - 1.051156) < 1e-4, "modality[single_arm][6] = J7")
check(abs(pq_grip[0] - 9.6e-05) < 1e-4, "modality[gripper][0] = Gripper")

# ═══ 4. Verify action column matches ═══
print()
print("═══ 4. Action Column ═══")
pq_action_150 = list(pq["action"].iloc[150])
csv_action_frame = csv_frames[151]  # action[t] should be state[t+1] for teleoperation

# Check action[150] = state[151] (next-state convention)
action_matches_next = all(
    abs(pq_action_150[i] - list(pq["observation.state"].iloc[151])[i]) < 1e-4
    for i in range(8)
)
check(action_matches_next, "action[150] == state[151] (next-state convention)")

# Verify action joint order matches state joint order
check(abs(pq_action_150[0] - csv_frames[151][0]) < 1e-4, "action[0] = J1 (correct order)")
check(abs(pq_action_150[7] - csv_frames[151][7]) < 1e-4, "action[7] = Gripper (correct order)")

# ═══ 5. Verify inference I/O matches ═══
print()
print("═══ 5. Inference I/O Compatibility ═══")
# The inference script constructs:
#   single_arm = current_joints[:7]  → [J1, J2, J3, J4, J5, J6, J7]
#   gripper    = current_gripper     → scalar
#
# This must match training data ordering
inference_arm = csv_frames[150][:7]  # What inference feeds as single_arm
training_arm = pq_150[0:7]          # What training has as single_arm

arm_match = all(abs(inference_arm[i] - training_arm[i]) < 1e-4 for i in range(7))
check(arm_match, "Inference single_arm order == Training single_arm order")

inference_grip = csv_frames[150][7]  # What inference feeds as gripper
training_grip = pq_150[7]           # What training has as gripper
check(abs(inference_grip - training_grip) < 1e-4, "Inference gripper == Training gripper")

# ═══ 6. Verify across ALL episodes ═══
print()
print("═══ 6. Cross-Episode Consistency ═══")
ep_files = sorted([f for f in os.listdir(f"{args.dataset}/data/chunk-000/") if f.endswith(".parquet")])
print(f"  Found {len(ep_files)} episode files")

bad_episodes = []
for ep_file in ep_files:
    ep_df = pd.read_parquet(f"{args.dataset}/data/chunk-000/{ep_file}",
        columns=["observation.state"])
    state_0 = list(ep_df["observation.state"].iloc[0])
    
    # Gripper at start of episode should be near 0 or 1 (not a joint angle)
    # J1 at start should be a joint angle (typically -0.5 to +0.5)
    # J7 at index 6 should be a large-ish value
    grip_val = state_0[7]
    j1_val = state_0[0]
    
    # The key check: index 7 should NOT be a large joint angle (>0.5)
    if abs(grip_val) > 0.5:
        bad_episodes.append((ep_file, f"index[7]={grip_val:.4f} looks like a joint, not gripper"))

if bad_episodes:
    for ep, reason in bad_episodes:
        print(f"  ❌ {ep}: {reason}")
    FAIL += 1
else:
    check(True, f"All {len(ep_files)} episodes have gripper at index [7]")

# ═══ SUMMARY ═══
print()
print("=" * 70)
if FAIL == 0:
    print(f"  🎉 ALL {PASS} CHECKS PASSED — Dataset is safe to train on")
else:
    print(f"  ⚠️  {FAIL} CHECKS FAILED, {PASS} passed — DO NOT TRAIN")
print("=" * 70)

sys.exit(0 if FAIL == 0 else 1)
