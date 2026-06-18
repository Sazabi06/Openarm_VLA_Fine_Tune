#!/usr/bin/env python3
"""
Episode Replay — plays back a recorded episode's action trajectory
directly to the bridge via UDP, bypassing the model entirely.

This verifies:
1. The recorded actions produce correct robot motion
2. The bridge/controller pipeline works end-to-end
3. The action values are in the correct range

Usage:
    conda activate lerobot
    python3 replay_episode.py [--episode 0] [--speed 1.0]
"""

import argparse
import json
import socket
import time
import numpy as np
import signal
import sys
import os

parser = argparse.ArgumentParser(description="Replay recorded episode")
parser.add_argument("--episode", type=int, default=0, help="Episode index to replay")
parser.add_argument("--speed", type=float, default=1.0, help="Playback speed multiplier (0.5=half speed)")
parser.add_argument("--fps", type=float, default=30.0, help="Recording FPS")
parser.add_argument("--start_frame", type=int, default=0, help="Start from this frame")
parser.add_argument("--dry_run", action="store_true", help="Print actions without sending")
args = parser.parse_args()

running = True
def signal_handler(sig, frame):
    global running
    running = False
signal.signal(signal.SIGINT, signal_handler)

print("=" * 60)
print("  Episode Replay — Direct Action Playback")
print("=" * 60)

# ── Load episode data ─────────────────────────────────────
print(f"\n[1/2] Loading episode {args.episode}...")
import pyarrow.parquet as pq

DATASET = os.path.expanduser("~/lerobot_dataset")
pf = pq.read_table(os.path.join(DATASET, "data/chunk-000/file-000.parquet"),
                    columns=["episode_index", "frame_index", "observation.state", "action"])

ep_col = pf.column("episode_index").to_pylist()
fi_col = pf.column("frame_index").to_pylist()
states_col = pf.column("observation.state").to_pylist()
actions_col = pf.column("action").to_pylist()

# Get frames for target episode
ep_frames = [(fi_col[i], states_col[i], actions_col[i]) 
             for i, e in enumerate(ep_col) if e == args.episode]
ep_frames.sort(key=lambda x: x[0])

total = len(ep_frames)
print(f"  Episode {args.episode}: {total} frames at {args.fps} fps = {total/args.fps:.1f}s")

# Show trajectory overview
print(f"\n  ── Trajectory Overview ──")
print(f"  {'Frame':>6s} | {'J1':>7s} {'J2':>7s} {'J3':>7s} {'J4':>7s} {'J5':>7s} {'J6':>7s} | {'J7':>7s} {'Grip':>7s}")
for i in range(0, total, max(1, total // 10)):
    _, state, action = ep_frames[i]
    js = " ".join([f"{v:+7.3f}" for v in action[:6]])
    extra = f"{action[6]:+7.3f} {action[7]:+7.3f}"
    print(f"  {i:6d} | {js} | {extra}")

# ── Setup UDP ─────────────────────────────────────────────
print(f"\n[2/2] Setting up UDP...")
if not args.dry_run:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    BRIDGE_ADDR = ("127.0.0.1", 5555)
    print(f"  ✅ UDP sender → localhost:5555")
else:
    print(f"  DRY RUN — printing only")

# ── Replay ─────────────────────────────────────────────────
action_period = 1.0 / (args.fps * args.speed)
start_idx = max(0, min(args.start_frame, total - 1))

print(f"\n{'=' * 60}")
print(f"  Replaying frames {start_idx}-{total-1} at {args.fps * args.speed:.0f} fps")
print(f"  Duration: {(total - start_idx) * action_period:.1f}s")
print(f"  Press Ctrl+C to stop")
print(f"{'=' * 60}\n")

time.sleep(2.0)  # Give user time to prepare
print("  Starting in 3...")
time.sleep(1.0)
print("  2...")
time.sleep(1.0)
print("  1...")
time.sleep(1.0)
print("  GO!\n")

for idx in range(start_idx, total):
    if not running:
        break
    
    t_start = time.time()
    frame_idx, state, action = ep_frames[idx]
    
    # action has 8 dims: [J1, J2, J3, J4, J5, J6, J7, Gripper]
    joints = action[:6]   # First 6 joints for JTC
    joint7 = action[6]    # Joint 7 (wrist roll)
    gripper = action[7]   # Gripper
    
    if not args.dry_run:
        msg = json.dumps({
            "joints": list(joints) + [joint7],  # Send all 7 joints
            "gripper": float(gripper),
            "step": idx,
            "chunk": 0,
        })
        sock.sendto(msg.encode(), BRIDGE_ADDR)
    
    # Print progress
    if idx % 30 == 0 or idx == start_idx:
        progress = (idx - start_idx) / max(1, total - start_idx - 1) * 100
        js = " ".join([f"{v:+.3f}" for v in joints])
        print(f"  [{progress:5.1f}%] Frame {idx:4d} | [{js}] | J7={joint7:+.3f} Grip={gripper:+.3f}")
    
    # Rate limit
    elapsed = time.time() - t_start
    sleep_time = action_period - elapsed
    if sleep_time > 0:
        time.sleep(sleep_time)

print(f"\n  ✅ Replay complete! ({idx - start_idx + 1} frames)")

if not args.dry_run:
    sock.close()
