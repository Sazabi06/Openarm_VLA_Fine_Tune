#!/usr/bin/env python3
"""
Standalone test for the fine-tuned SmolVLA model.
Bypasses ROS2 entirely — reads cameras directly via pyrealsense2.

Usage:
    1. Stop any ROS2 camera nodes first (Ctrl+C in that terminal)
    2. Run:
        conda activate lerobot
        python3 test_finetuned_model.py
"""

import time
import numpy as np

# ── 1. Load the fine-tuned model ──────────────────────────
print("=" * 60)
print("  SmolVLA Fine-Tuned Model Test")
print("=" * 60)

CHECKPOINT = "/home/user/smolvla_finetuned/checkpoints/005000/pretrained_model"
INSTRUCTION = "Pick up the bottle"

print(f"\n[1/4] Loading model from checkpoint...")
import torch
from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy

model = SmolVLAPolicy.from_pretrained(CHECKPOINT)
model = model.to(device="cuda")
model.eval()
model.reset()  # Initialize action queue

vram_mb = torch.cuda.memory_allocated() / 1e6
print(f"  ✅ Model loaded on GPU ({vram_mb:.0f} MB VRAM)")

# ── 2. Tokenize the instruction ──────────────────────────
print(f"\n[2/4] Tokenizing instruction: '{INSTRUCTION}'")
from transformers import AutoTokenizer

tokenizer = AutoTokenizer.from_pretrained(model.config.vlm_model_name)
max_len = model.config.tokenizer_max_length  # 48

tokenized = tokenizer(
    [INSTRUCTION],
    max_length=max_len,
    truncation=True,
    padding="max_length",
    return_tensors="pt",
)
lang_tokens = tokenized["input_ids"].to(device="cuda")         # (1, 48)
lang_mask = tokenized["attention_mask"].bool().to(device="cuda")  # (1, 48)
print(f"  ✅ Tokenized to {lang_tokens.shape[1]} tokens")

# ── 3. Open cameras ──────────────────────────────────────
print(f"\n[3/4] Opening RealSense cameras...")
import pyrealsense2 as rs

# Head camera (D435i)
pipe_head = rs.pipeline()
cfg_head = rs.config()
cfg_head.enable_device('243122070766')
cfg_head.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_head.start(cfg_head)
except RuntimeError as e:
    print(f"\n  ❌ Head camera busy! Stop ROS2 camera_bringup first (Ctrl+C).")
    print(f"     Error: {e}")
    exit(1)

# Wrist camera (D405)
pipe_wrist = rs.pipeline()
cfg_wrist = rs.config()
cfg_wrist.enable_device('335122273029')
cfg_wrist.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 30)
try:
    pipe_wrist.start(cfg_wrist)
except RuntimeError as e:
    print(f"\n  ❌ Wrist camera busy! Stop ROS2 camera_bringup first (Ctrl+C).")
    print(f"     Error: {e}")
    pipe_head.stop()
    exit(1)

time.sleep(1.0)
print("  ✅ Both cameras streaming")

# ── 4. Run inference loop ─────────────────────────────────
print(f"\n[4/4] Running inference...")
print("      Press Ctrl+C to stop\n")

# Dummy joint state (zeros) since we don't have ROS2 joint data
dummy_state = [0.0] * 6

step = 0
try:
    while True:
        t0 = time.time()

        # Grab frames
        head_frames = pipe_head.wait_for_frames()
        head_color = head_frames.get_color_frame()
        head_np = np.asanyarray(head_color.get_data())  # (480, 640, 3) uint8

        wrist_frames = pipe_wrist.wait_for_frames()
        wrist_color = wrist_frames.get_color_frame()
        wrist_np = np.asanyarray(wrist_color.get_data())  # (480, 640, 3) uint8

        # Convert to tensors: (batch=1, channels=3, H, W), float32 in [0, 1]
        head_tensor = torch.from_numpy(head_np).permute(2, 0, 1).unsqueeze(0).float() / 255.0
        wrist_tensor = torch.from_numpy(wrist_np).permute(2, 0, 1).unsqueeze(0).float() / 255.0

        # Move to GPU — keep images as float32, model handles casting internally
        head_tensor = head_tensor.to(device="cuda")
        wrist_tensor = wrist_tensor.to(device="cuda")
        state_tensor = torch.tensor([dummy_state], dtype=torch.float32, device="cuda")  # (1, 6)

        # Build batch with all required keys
        # NOTE: lang_tokens stay as int64 (token IDs), images as float32
        batch = {
            "observation.images.camera1": head_tensor,
            "observation.images.camera2": wrist_tensor,
            "observation.state": state_tensor,
            "observation.language.tokens": lang_tokens,
            "observation.language.attention_mask": lang_mask,
        }

        # Run inference
        with torch.no_grad():
            action = model.select_action(batch)

        # Parse output
        if isinstance(action, torch.Tensor):
            action = action.cpu().float().numpy()

        dt = time.time() - t0
        hz = 1.0 / dt if dt > 0 else 0

        if action.ndim > 1:
            action = action[0]

        joints_str = " ".join([f"{v:+.4f}" for v in action[:6]])
        extra = " ".join([f"{v:+.4f}" for v in action[6:]])

        step += 1
        print(f"Step {step:4d} | {hz:5.1f} Hz | "
              f"Joints: [{joints_str}] | Extra: [{extra}]")

        # Run at ~5 Hz max
        elapsed = time.time() - t0
        if elapsed < 0.2:
            time.sleep(0.2 - elapsed)

except KeyboardInterrupt:
    print("\n\nStopping...")
finally:
    pipe_head.stop()
    pipe_wrist.stop()
    print("Cameras closed. Done!")
