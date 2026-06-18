#!/usr/bin/env python3
"""
Compare GR00T inference predictions vs ground-truth training data.

Feeds the model the EXACT same images and states from a training episode
and compares predicted actions to ground-truth frame by frame.

This is the definitive test for whether the model learned correctly.
"""
import os, sys, csv, json, time
import numpy as np
import cv2

# Set HF_TOKEN in your environment before running (do NOT hardcode): export HF_TOKEN=hf_xxx
sys.path.insert(0, os.path.expanduser('~/Isaac-GR00T'))

EP_DIR = os.path.expanduser('~/lerobot_data/episode_0000')
CKPT = os.path.expanduser('~/gr00t_checkpoints/checkpoint-500-v2')
OUT_FILE = os.path.expanduser('~/inference_vs_gt_comparison.csv')

# ── Load training data ─────────────────────────────────────
print("Loading training data...")
with open(f'{EP_DIR}/joints.csv') as f:
    rows = list(csv.DictReader(f))

gt_joints = []
for row in rows:
    joints = [float(row[f'pos_{i}']) for i in range(7)]
    grip = float(row['pos_7'])
    gt_joints.append(joints + [grip])
gt_arr = np.array(gt_joints)

head_files = sorted(os.listdir(f'{EP_DIR}/head_cam'))
wrist_files = sorted(os.listdir(f'{EP_DIR}/wrist_cam'))
n_frames = min(len(gt_joints), len(head_files), len(wrist_files))
print(f"  {n_frames} frames, {n_frames/30:.1f}s at 30fps")

# ── Load model ─────────────────────────────────────────────
print("Loading model...")
from gr00t.policy.gr00t_policy import Gr00tPolicy
policy = Gr00tPolicy(
    model_path=CKPT,
    embodiment_tag='new_embodiment',
    device='cuda'
)
print("  Model loaded on GPU")

# ── Run inference at key frames ────────────────────────────
# For each frame, feed the REAL state + images and get predicted action
test_frames = list(range(0, min(n_frames, 800), 10))  # Every 10th frame

print(f"\nRunning inference at {len(test_frames)} frames...")
print(f"{'Frame':>5} | {'Joint':>5} | {'GT_state':>10} | {'GT_next':>10} | {'Predicted':>10} | {'GT_delta':>10} | {'Pred_delta':>10} | {'Status':>8}")
print("-" * 95)

results = []
for frame_idx in test_frames:
    # Load images
    head_img = cv2.cvtColor(
        cv2.imread(f'{EP_DIR}/head_cam/{head_files[frame_idx]}'),
        cv2.COLOR_BGR2RGB)
    wrist_img = cv2.cvtColor(
        cv2.imread(f'{EP_DIR}/wrist_cam/{wrist_files[frame_idx]}'),
        cv2.COLOR_BGR2RGB)

    # Current state from training data
    state = gt_joints[frame_idx][:7]
    grip = gt_joints[frame_idx][7]
    
    # GT next state (1 step ahead)
    next_idx = min(frame_idx + 1, n_frames - 1)
    gt_next = gt_joints[next_idx][:7]

    # Build observation
    obs = {
        'video': {
            'front': np.array(head_img)[None, None],   # (1,1,H,W,3)
            'wrist': np.array(wrist_img)[None, None],
        },
        'state': {
            'single_arm': np.array([state], dtype=np.float32)[None],  # (1,1,7)
            'gripper': np.array([[[grip]]], dtype=np.float32),         # (1,1,1)
        },
        'language': {
            'annotation.human.task_description': [['Pick up the bottle']],
        },
    }

    # Run inference
    action, _ = policy.get_action(obs)
    pred = action['single_arm'][0][0]  # First step of 16-step chunk
    pred_grip = action['gripper'][0][0, 0]

    # Compare per-joint
    for j in range(7):
        gt_delta = gt_next[j] - state[j]
        pred_delta = float(pred[j]) - state[j]
        
        # Check if sign matches (when GT delta is significant)
        if abs(gt_delta) > 0.005:
            sign_ok = (gt_delta > 0) == (pred_delta > 0)
            status = "OK" if sign_ok else "FLIP"
        else:
            status = "~zero"
        
        results.append({
            'frame': frame_idx,
            'joint': j + 1,
            'gt_state': state[j],
            'gt_next': gt_next[j],
            'predicted': float(pred[j]),
            'gt_delta': gt_delta,
            'pred_delta': pred_delta,
            'status': status,
        })

        if frame_idx % 50 == 0:  # Print every 50th frame
            print(f"{frame_idx:5d} | J{j+1:>4} | {state[j]:+10.4f} | {gt_next[j]:+10.4f} | {pred[j]:+10.4f} | {gt_delta:+10.4f} | {pred_delta:+10.4f} | {status:>8}")

# ── Save full results ──────────────────────────────────────
with open(OUT_FILE, 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=results[0].keys())
    w.writeheader()
    w.writerows(results)
print(f"\n✅ Full results saved to {OUT_FILE}")

# ── Summary statistics ─────────────────────────────────────
print("\n=== PER-JOINT SUMMARY ===")
print(f"{'Joint':>5} | {'Avg GT Δ':>10} | {'Avg Pred Δ':>10} | {'Ratio':>8} | {'Sign Flips':>10} | {'Correlation':>12}")
print("-" * 75)

for j in range(7):
    j_results = [r for r in results if r['joint'] == j + 1]
    gt_deltas = [r['gt_delta'] for r in j_results]
    pred_deltas = [r['pred_delta'] for r in j_results]
    
    # Only count frames with significant GT motion
    sig_results = [r for r in j_results if abs(r['gt_delta']) > 0.005]
    flips = sum(1 for r in sig_results if r['status'] == 'FLIP')
    total_sig = len(sig_results)
    
    gt_arr_j = np.array(gt_deltas)
    pred_arr_j = np.array(pred_deltas)
    
    avg_gt = np.mean(np.abs(gt_arr_j))
    avg_pred = np.mean(np.abs(pred_arr_j))
    ratio = avg_pred / avg_gt if avg_gt > 0.001 else float('inf')
    
    # Correlation
    if np.std(gt_arr_j) > 0.001 and np.std(pred_arr_j) > 0.001:
        corr = np.corrcoef(gt_arr_j, pred_arr_j)[0, 1]
    else:
        corr = 0.0
    
    flip_str = f"{flips}/{total_sig}" if total_sig > 0 else "N/A"
    print(f"   J{j+1} | {avg_gt:+10.4f} | {avg_pred:+10.4f} | {ratio:8.2f}x | {flip_str:>10} | {corr:+12.3f}")

# ── Trajectory comparison (cumulative positions) ───────────
print("\n=== TRAJECTORY COMPARISON (predicted vs GT at key frames) ===")
print(f"{'Frame':>5} | {'Src':>4} | {'J1':>8} {'J2':>8} {'J3':>8} {'J4':>8} {'J5':>8} {'J6':>8} {'J7':>8}")
print("-" * 80)

for frame_idx in [0, 100, 200, 300, 500, 700]:
    if frame_idx >= n_frames:
        continue
    gt = gt_joints[frame_idx]
    print(f"{frame_idx:5d} |   GT | {' '.join(f'{v:+.4f}' for v in gt[:7])}")
    
    # Find the prediction for this frame
    matching = [r for r in results if r['frame'] == frame_idx]
    if matching:
        pred_vals = [r['predicted'] for r in matching[:7]]
        print(f"      | Pred | {' '.join(f'{v:+.4f}' for v in pred_vals)}")
        diffs = [pred_vals[i] - gt[i] for i in range(7)]
        print(f"      | Diff | {' '.join(f'{v:+.4f}' for v in diffs)}")
    print()

print("Done!")
