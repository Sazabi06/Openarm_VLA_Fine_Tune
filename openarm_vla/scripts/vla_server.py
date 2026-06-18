#!/usr/bin/env python3
"""
VLA Inference Server v4 — Smooth execution with temporal filtering.

Key improvements over v3:
- Exponential moving average (EMA) smoothing between actions
- Only executes first N actions of each chunk (temporal action chunking)
- Continuous state feedback from robot
- Proper chunk overlap for smooth transitions

Runs in the conda 'lerobot' environment (Python 3.12).
"""

import argparse
import json
import socket
import time
import numpy as np
import signal
import sys
import os

# ── Arguments ─────────────────────────────────────────────
parser = argparse.ArgumentParser(description="VLA Inference Server v4")
parser.add_argument("--checkpoint",
    default="/home/user/smolvla_finetuned/checkpoints/005000/pretrained_model",
    help="Path to fine-tuned model checkpoint")
parser.add_argument("--instruction",
    default="Pick up the bottle",
    help="Language instruction for the task")
parser.add_argument("--dataset_fps", type=float, default=30.0,
    help="Dataset recording FPS (default: 30)")
parser.add_argument("--execute_steps", type=int, default=10,
    help="Number of steps from each chunk to execute before re-planning (default: 10)")
parser.add_argument("--ema_alpha", type=float, default=0.7,
    help="EMA smoothing factor: 0=full smooth, 1=no smooth (default: 0.7)")
parser.add_argument("--head_serial", default="243122070766",
    help="RealSense serial for head camera")
parser.add_argument("--wrist_serial", default="335122273029",
    help="RealSense serial for wrist camera")
args = parser.parse_args()

# ── Graceful shutdown ─────────────────────────────────────
running = True
def signal_handler(sig, frame):
    global running
    running = False
signal.signal(signal.SIGINT, signal_handler)

# ── 1. Load the fine-tuned model ──────────────────────────
print("=" * 60)
print("  VLA Inference Server v4 — smooth execution")
print("=" * 60)

print(f"\n[1/5] Loading model from checkpoint...")
import torch
import safetensors.torch as st
from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy

model = SmolVLAPolicy.from_pretrained(args.checkpoint)
model = model.to(device="cuda")
model.eval()
model.reset()

CHUNK_SIZE = model.config.n_action_steps  # 50
vram_mb = torch.cuda.memory_allocated() / 1e6
print(f"  ✅ Model loaded (chunk={CHUNK_SIZE}, execute={args.execute_steps}, "
      f"α={args.ema_alpha}, {vram_mb:.0f} MB)")

# ── 2. Load normalization parameters ─────────────────────
print(f"\n[2/5] Loading normalization parameters...")
checkpoint_dir = args.checkpoint

pre_data = st.load_file(os.path.join(checkpoint_dir,
    "policy_preprocessor_step_5_normalizer_processor.safetensors"))
state_mean = pre_data["observation.state.mean"].numpy()[:6]
state_std = pre_data["observation.state.std"].numpy()[:6]

post_data = st.load_file(os.path.join(checkpoint_dir,
    "policy_postprocessor_step_0_unnormalizer_processor.safetensors"))
action_mean = post_data["action.mean"].numpy()
action_std = post_data["action.std"].numpy()
print(f"  ✅ Normalization loaded")

# ── 3. Tokenize the instruction ──────────────────────────
print(f"\n[3/5] Tokenizing instruction: '{args.instruction}'")
from transformers import AutoTokenizer

tokenizer = AutoTokenizer.from_pretrained(model.config.vlm_model_name)
tokenized = tokenizer(
    [args.instruction],
    max_length=model.config.tokenizer_max_length,
    truncation=True,
    padding="max_length",
    return_tensors="pt",
)
lang_tokens = tokenized["input_ids"].to("cuda")
lang_mask = tokenized["attention_mask"].bool().to("cuda")
print(f"  ✅ Tokenized")

# ── 4. Open cameras ──────────────────────────────────────
print(f"\n[4/5] Opening RealSense cameras...")
import pyrealsense2 as rs

pipe_head = rs.pipeline()
cfg_head = rs.config()
cfg_head.enable_device(args.head_serial)
cfg_head.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_head.start(cfg_head)
except RuntimeError as e:
    print(f"  ❌ Head camera busy! Error: {e}")
    sys.exit(1)

pipe_wrist = rs.pipeline()
cfg_wrist = rs.config()
cfg_wrist.enable_device(args.wrist_serial)
cfg_wrist.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_wrist.start(cfg_wrist)
except RuntimeError as e:
    print(f"  ❌ Wrist camera busy! Error: {e}")
    pipe_head.stop()
    sys.exit(1)

time.sleep(1.0)
print("  ✅ Both cameras streaming")

# ── 5. Setup UDP ──────────────────────────────────────────
print(f"\n[5/5] Setting up UDP...")
send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
BRIDGE_ADDR = ("127.0.0.1", 5555)

recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
recv_sock.bind(("127.0.0.1", 5556))
recv_sock.setblocking(False)
print(f"  ✅ UDP ready")

# ── 6. Main loop ─────────────────────────────────────────
action_period = 1.0 / args.dataset_fps
execute_steps = min(args.execute_steps, CHUNK_SIZE)

# Start with home position (J1..J6 from ROS2)
current_joints = [0.0, -0.02, -0.006, 0.086, -0.045, -0.079]
current_gripper = 0.0  # Finger joint position
# Model order: [Grip, J1, J2, J3, J4, J5, J6, J7] = 8 dims
last_sent_action = np.array([current_gripper] + current_joints + [0.0], dtype=np.float32)  # grip + J1-J6 + J7=0

print(f"\n{'=' * 60}")
print(f"  Execute {execute_steps} of {CHUNK_SIZE} steps per chunk")
print(f"  Re-plan every {execute_steps * action_period:.2f}s")
print(f"  EMA smoothing α={args.ema_alpha}")
print(f"  Instruction: '{args.instruction}'")
print(f"  Press Ctrl+C to stop")
print(f"{'=' * 60}\n")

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
                current_joints = fb["joints"]    # [J1..J6] from ROS2
                current_gripper = fb.get("gripper", 0.0)  # finger position
        except BlockingIOError:
            pass

        # ── Grab fresh camera frame ────────────────────
        try:
            head_frames = pipe_head.wait_for_frames(timeout_ms=5000)
            wrist_frames = pipe_wrist.wait_for_frames(timeout_ms=5000)
        except RuntimeError:
            print("⚠️  Camera timeout — skipping this chunk")
            continue

        head_color = head_frames.get_color_frame()
        wrist_color = wrist_frames.get_color_frame()
        if not head_color or not wrist_color:
            print("⚠️  No color frame — skipping")
            continue

        head_np = np.asanyarray(head_color.get_data())
        wrist_np = np.asanyarray(wrist_color.get_data())

        # ── Normalize state ────────────────────────────
        # Model expects: [Grip, J1, J2, J3, J4, J5] (parquet alphabetical order)
        raw_state = np.array([current_gripper] + current_joints[:5], dtype=np.float32)
        norm_state = (raw_state - state_mean) / (state_std + 1e-8)

        # ── Build batch ────────────────────────────────
        head_t = torch.from_numpy(head_np).permute(2, 0, 1).unsqueeze(0).float().to("cuda") / 255.0
        wrist_t = torch.from_numpy(wrist_np).permute(2, 0, 1).unsqueeze(0).float().to("cuda") / 255.0
        state_t = torch.tensor([norm_state.tolist()], dtype=torch.float32, device="cuda")

        batch = {
            "observation.images.camera1": head_t,
            "observation.images.camera2": wrist_t,
            "observation.state": state_t,
            "observation.language.tokens": lang_tokens,
            "observation.language.attention_mask": lang_mask,
        }

        # ── Generate full chunk ────────────────────────
        model.reset()
        t_infer = time.time()
        chunk_actions = []
        with torch.no_grad():
            for i in range(CHUNK_SIZE):
                action = model.select_action(batch)
                if isinstance(action, torch.Tensor):
                    action = action.cpu().float().numpy()
                if action.ndim > 1:
                    action = action[0]
                raw_action = action * action_std + action_mean
                chunk_actions.append(raw_action)

        infer_time = time.time() - t_infer
        print(f"\n[Chunk {chunk_num}] {infer_time:.2f}s | "
              f"state=[{' '.join(f'{v:+.3f}' for v in raw_state)}]")
        print(f"  actions[0]: [{' '.join(f'{v:+.3f}' for v in chunk_actions[0][:6])}]")
        print(f"  actions[{execute_steps-1}]: [{' '.join(f'{v:+.3f}' for v in chunk_actions[execute_steps-1][:6])}]")

        # ── Send entire chunk to bridge as one message ──
        # Model output order: [Grip, J1, J2, J3, J4, J5, J6, J7]
        # Bridge expects: joints=[J1..J7], gripper=grip_value
        chunk_data = []
        for i in range(execute_steps):
            raw_action = chunk_actions[i]
            # Apply EMA smoothing
            smoothed = args.ema_alpha * raw_action + (1.0 - args.ema_alpha) * last_sent_action
            last_sent_action = smoothed.copy()
            # Remap: model[0]=Grip, model[1:8]=[J1..J7]
            chunk_data.append({
                "joints": smoothed[1:8].tolist(),  # J1..J7
                "gripper": float(smoothed[0]),      # Grip (model output[0])
            })

        total_steps += execute_steps

        msg = json.dumps({
            "type": "chunk",
            "actions": chunk_data,
            "fps": args.dataset_fps,
            "step": total_steps,
            "chunk": chunk_num,
        })
        send_sock.sendto(msg.encode(), BRIDGE_ADDR)

        # Update state for next chunk (J1..J6 from last action)
        current_joints = chunk_data[-1]["joints"][:6]  # J1..J6
        current_gripper = chunk_data[-1]["gripper"]

        # Print summary
        js0 = " ".join([f"{v:+.4f}" for v in chunk_data[0]["joints"][:6]])
        jsN = " ".join([f"{v:+.4f}" for v in chunk_data[-1]["joints"][:6]])
        print(f"  Sent {len(chunk_data)} waypoints to bridge")
        print(f"  [{js0}] grip={chunk_data[0]['gripper']:+.3f}")
        print(f"  [{jsN}] grip={chunk_data[-1]['gripper']:+.3f}")

        # Wait for chunk to execute, checking for joint feedback
        chunk_duration = execute_steps * action_period
        t_wait_start = time.time()
        while running and (time.time() - t_wait_start) < chunk_duration:
            try:
                data, _ = recv_sock.recvfrom(1024)
                current_joints = json.loads(data.decode())["joints"]
            except BlockingIOError:
                pass
            time.sleep(0.01)

except Exception as e:
    print(f"\n❌ Error: {e}")
    import traceback
    traceback.print_exc()

finally:
    print("\nShutting down...")
    pipe_head.stop()
    pipe_wrist.stop()
    send_sock.close()
    recv_sock.close()
    print("Done!")
