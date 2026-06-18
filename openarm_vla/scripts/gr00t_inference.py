#!/usr/bin/env python3
"""
GR00T N1.7 Inference Server for OpenArm.

Loads the fine-tuned GR00T checkpoint, captures camera frames,
runs inference, and sends action chunks to the VLA bridge via UDP.

Same proven architecture as vla_server.py (SmolVLA), adapted for
GR00T's observation/action API.

Run with:
    conda activate gr00t
    python3 gr00t_inference.py --instruction "Pick up the bottle"
    python3 gr00t_inference.py --dry-run  # skip cameras, use zeros
"""

import os
import sys

# Fix nccl symbol conflict before any torch import
_nccl = os.path.expanduser(
    "~/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2"
)
if os.path.exists(_nccl):
    os.environ.setdefault("LD_PRELOAD", _nccl)

# HuggingFace token needed for Cosmos-Reason2-2B processor.
# Set it in your environment before running (do NOT hardcode): export HF_TOKEN=hf_xxx
# huggingface_hub reads HF_TOKEN from the environment automatically.

import argparse
import json
import signal
import socket
import time

import numpy as np
import torch

# ── Arguments ─────────────────────────────────────────────
parser = argparse.ArgumentParser(description="GR00T N1.7 Inference Server")
parser.add_argument("--checkpoint",
    default=os.path.expanduser("~/gr00t_checkpoints/checkpoint-500-v2"),
    help="Path to fine-tuned checkpoint")
parser.add_argument("--instruction",
    default="Pick up the bottle",
    help="Language instruction for the task")
parser.add_argument("--execute-steps", type=int, default=4,
    help="Steps from each 16-step chunk to execute before re-planning (default: 4)")
parser.add_argument("--ema-alpha", type=float, default=0.7,
    help="EMA smoothing factor: 0=full smooth, 1=no smooth (default: 0.7)")
parser.add_argument("--dataset-fps", type=float, default=30.0,
    help="Dataset recording FPS (default: 30)")
parser.add_argument("--head-serial", default="243122070766",
    help="RealSense serial for head camera (D435i)")
parser.add_argument("--wrist-serial", default="335122273029",
    help="RealSense serial for wrist camera (D405)")
parser.add_argument("--dry-run", action="store_true",
    help="Skip cameras, use zero observations")
parser.add_argument("--action-scale", type=float, default=1.0,
    help="Scale factor for action deltas (>1 = bolder motion, default: 1.0)")
args = parser.parse_args()

# ── Graceful shutdown ─────────────────────────────────────
running = True
def signal_handler(sig, frame):
    global running
    running = False
signal.signal(signal.SIGINT, signal_handler)

# ── 1. Load the model ────────────────────────────────────
print("=" * 60)
print("  GR00T N1.7 Inference Server")
print("=" * 60)

print(f"\n[1/4] Loading model from {args.checkpoint}...")
sys.path.insert(0, os.path.expanduser("~/Isaac-GR00T/examples/OpenArm"))
import openarm_config  # noqa: F401 — registers NEW_EMBODIMENT modality

# Detect CUDA availability (RTX 5080 sm_120 not supported by PyTorch 2.7.1)
use_cuda = torch.cuda.is_available()
try:
    if use_cuda:
        torch.zeros(1).cuda()
except Exception:
    use_cuda = False

if use_cuda:
    device = "cuda"
else:
    device = "cpu"
    print("  ⚠️  CUDA not available — using CPU (slower)")
    # Patch flash_attention_2 → eager for CPU
    cfg_path = os.path.join(args.checkpoint, "config.json")
    with open(cfg_path) as f:
        cfg = json.load(f)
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
    embodiment_tag="new_embodiment",
    model_path=args.checkpoint,
    device=device,
)

ACTION_HORIZON = len(policy.modality_configs["action"].delta_indices)  # 16
if use_cuda:
    vram_mb = torch.cuda.memory_allocated() / 1e6
    print(f"  ✅ Model loaded (horizon={ACTION_HORIZON}, "
          f"execute={args.execute_steps}, α={args.ema_alpha}, {vram_mb:.0f} MB)")
else:
    print(f"  ✅ Model loaded on CPU (horizon={ACTION_HORIZON}, "
          f"execute={args.execute_steps}, α={args.ema_alpha})")

# ── 2. Open cameras ──────────────────────────────────────
if not args.dry_run:
    print(f"\n[2/4] Opening RealSense cameras...")
    import pyrealsense2 as rs

    pipe_head = rs.pipeline()
    cfg_head = rs.config()
    cfg_head.enable_device(args.head_serial)
    cfg_head.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
    try:
        pipe_head.start(cfg_head)
    except RuntimeError as e:
        print(f"  ❌ Head camera failed: {e}")
        sys.exit(1)

    pipe_wrist = rs.pipeline()
    cfg_wrist = rs.config()
    cfg_wrist.enable_device(args.wrist_serial)
    cfg_wrist.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
    try:
        pipe_wrist.start(cfg_wrist)
    except RuntimeError as e:
        print(f"  ❌ Wrist camera failed: {e}")
        pipe_head.stop()
        sys.exit(1)

    time.sleep(1.0)
    print("  ✅ Both cameras streaming")
else:
    print(f"\n[2/4] DRY RUN — skipping cameras")

# ── 3. Setup UDP ──────────────────────────────────────────
print(f"\n[3/4] Setting up UDP...")
send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
BRIDGE_ADDR = ("127.0.0.1", 5555)

recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
recv_sock.bind(("127.0.0.1", 5556))
recv_sock.setblocking(False)
print(f"  ✅ Send→:5555, Recv←:5556")

# ── 4. Main loop ─────────────────────────────────────────
execute_steps = min(args.execute_steps, ACTION_HORIZON)
action_period = 1.0 / args.dataset_fps

# Current state (updated from bridge feedback)
# Initialize to episode 0 starting position (from lerobot_data/episode_0000/joints.csv)
# This is an EXACT state the model saw during training
current_joints = [-0.020, -0.006, 0.086, -0.045, -0.079, -0.023, 0.184]
current_gripper = 0.0  # gripper closed at episode start

# Safety: real V10 joint limits from openarm_description/config/arm/v10/joint_limits.yaml
JOINT_LIMITS_LOW  = np.array([-1.396, -1.745, -1.571,  0.000, -1.571, -0.785, -1.571], dtype=np.float32)
JOINT_LIMITS_HIGH = np.array([ 3.491,  1.745,  1.571,  2.443,  1.571,  0.785,  1.571], dtype=np.float32)

# Training data range — clamp to prevent out-of-distribution extrapolation
# From episode_0000 analysis: per-joint [min, max] with small margin
#                                J1     J2     J3     J4     J5     J6     J7
TRAIN_RANGE_LOW  = np.array([-0.50, -0.02, -0.50, -0.10, -0.70, -0.05, -0.55], dtype=np.float32)
TRAIN_RANGE_HIGH = np.array([ 0.50,  0.68,  0.10,  1.50,  0.52,  0.86,  1.65], dtype=np.float32)

# Track last sent action for EMA smoothing
# [J1..J7] as absolute positions
last_sent_joints = np.array(current_joints, dtype=np.float32)

print(f"\n[4/4] Starting inference loop")
print(f"  {'=' * 50}")
print(f"  Execute {execute_steps} of {ACTION_HORIZON} steps per chunk")
print(f"  Re-plan every {execute_steps * action_period:.2f}s")
print(f"  EMA α={args.ema_alpha}")
print(f"  Instruction: '{args.instruction}'")
print(f"  Mode: {'DRY RUN' if args.dry_run else 'LIVE'}")
print(f"  Press Ctrl+C to stop")
print(f"  {'=' * 50}\n")

chunk_num = 0
total_steps = 0

try:
    while running:
        chunk_num += 1

        # ── Get latest joint feedback from bridge ──────
        try:
            while True:
                data, _ = recv_sock.recvfrom(1024)
                fb = json.loads(data.decode())
                current_joints = fb["joints"][:7]
                current_gripper = fb.get("gripper", 0.5)
        except BlockingIOError:
            pass

        # ── Grab camera frames ─────────────────────────
        if not args.dry_run:
            try:
                head_frames = pipe_head.wait_for_frames(timeout_ms=5000)
                wrist_frames = pipe_wrist.wait_for_frames(timeout_ms=5000)
            except RuntimeError:
                print("⚠️  Camera timeout — skipping")
                continue

            head_color = head_frames.get_color_frame()
            wrist_color = wrist_frames.get_color_frame()
            if not head_color or not wrist_color:
                print("⚠️  No color frame — skipping")
                continue

            head_np = np.asanyarray(head_color.get_data())   # (480, 640, 3) uint8
            wrist_np = np.asanyarray(wrist_color.get_data())  # (480, 640, 3) uint8
        else:
            head_np = np.zeros((480, 640, 3), dtype=np.uint8)
            wrist_np = np.zeros((480, 640, 3), dtype=np.uint8)

        # ── Build observation dict ─────────────────────
        # v2 checkpoint trained on correct ordering: [J1..J7] as single_arm, [grip] as gripper
        observation = {
            "video": {
                "front": head_np[np.newaxis, np.newaxis],    # (1,1,480,640,3)
                "wrist": wrist_np[np.newaxis, np.newaxis],   # (1,1,480,640,3)
            },
            "state": {
                "single_arm": np.array(
                    [current_joints[:7]], dtype=np.float32
                )[np.newaxis],  # (1,1,7)
                "gripper": np.array(
                    [[[current_gripper]]], dtype=np.float32
                ),  # (1,1,1)
            },
            "language": {
                "annotation.human.task_description": [[args.instruction]],
            },
        }

        # ── Run inference ──────────────────────────────
        t0 = time.time()
        action, info = policy.get_action(observation)
        infer_time = time.time() - t0

        # v2 checkpoint outputs directly: single_arm=[J1..J7], gripper=[grip]
        arm_abs = action["single_arm"][0]    # (16, 7) = [J1..J7] absolute positions
        gripper_abs = action["gripper"][0]   # (16, 1) = gripper absolute position

        # Scale action deltas if model is too timid
        if args.action_scale != 1.0:
            state_arr = np.array(current_joints[:7], dtype=np.float32)
            for i in range(arm_abs.shape[0]):
                delta = arm_abs[i] - state_arr
                arm_abs[i] = state_arr + delta * args.action_scale

        delta_0 = np.linalg.norm(arm_abs[0] - np.array(current_joints[:7]))
        delta_15 = np.linalg.norm(arm_abs[15] - np.array(current_joints[:7]))
        print(f"\n[Chunk {chunk_num}] {infer_time:.2f}s | "
              f"state=[{' '.join(f'{v:+.3f}' for v in current_joints[:6])}]")
        print(f"  action[ 0]: [{' '.join(f'{v:+.4f}' for v in arm_abs[0])}] Δ={delta_0:.3f}")
        print(f"  action[15]: [{' '.join(f'{v:+.4f}' for v in arm_abs[15])}] Δ={delta_15:.3f}")

        # ── Apply EMA smoothing, clamp to limits, and send ──
        # Send ALL steps of the action horizon (16 steps = 0.53s at 30fps)
        # The bridge will subsample for smooth JTC interpolation.
        # Previously we only sent execute_steps (4), which missed the
        # big reaching motion in steps 8-15.
        chunk_data = []
        for i in range(ACTION_HORIZON):
            target = arm_abs[i]

            # EMA smoothing for smooth motion
            smoothed = args.ema_alpha * target + (1.0 - args.ema_alpha) * last_sent_joints
            # Clamp to training range first (prevents OOD extrapolation)
            smoothed = np.clip(smoothed, TRAIN_RANGE_LOW, TRAIN_RANGE_HIGH)
            # Then hardware limits as safety backup
            smoothed = np.clip(smoothed, JOINT_LIMITS_LOW, JOINT_LIMITS_HIGH)
            last_sent_joints = smoothed.copy()

            grip_val = float(np.clip(gripper_abs[i, 0], 0.0, 1.0))

            chunk_data.append({
                "joints": smoothed.tolist(),  # [J1..J7] absolute
                "gripper": grip_val,           # absolute 0-1
            })

        total_steps += ACTION_HORIZON

        # Send chunk to bridge (same format as SmolVLA)
        msg = json.dumps({
            "type": "chunk",
            "actions": chunk_data,
            "fps": args.dataset_fps,
            "step": total_steps,
            "chunk": chunk_num,
        })
        send_sock.sendto(msg.encode(), BRIDGE_ADDR)

        # Closed-loop: feed predicted position as next state.
        # On real robot, this is replaced by actual encoder readings (via UDP feedback).
        # In dry-run, we must self-feed or the model always sees the initial (zero) state.
        if args.dry_run:
            current_joints = chunk_data[-1]["joints"]
            current_gripper = chunk_data[-1]["gripper"]

        # Print summary
        js0 = " ".join([f"{v:+.4f}" for v in chunk_data[0]["joints"][:6]])
        jsN = " ".join([f"{v:+.4f}" for v in chunk_data[-1]["joints"][:6]])
        print(f"  Sent {len(chunk_data)} waypoints to bridge")
        print(f"  [{js0}] grip={chunk_data[0]['gripper']:.3f}")
        print(f"  [{jsN}] grip={chunk_data[-1]['gripper']:.3f}")

        # Wait for chunk execution, collecting feedback
        chunk_duration = ACTION_HORIZON * action_period
        t_wait = time.time()
        while running and (time.time() - t_wait) < chunk_duration:
            try:
                data, _ = recv_sock.recvfrom(1024)
                fb = json.loads(data.decode())
                current_joints = fb["joints"][:7]
                current_gripper = fb.get("gripper", 0.5)
            except BlockingIOError:
                pass
            time.sleep(0.01)

except Exception as e:
    print(f"\n❌ Error: {e}")
    import traceback
    traceback.print_exc()

finally:
    print("\nShutting down...")
    if not args.dry_run:
        pipe_head.stop()
        pipe_wrist.stop()
    send_sock.close()
    recv_sock.close()
    print("Done!")
