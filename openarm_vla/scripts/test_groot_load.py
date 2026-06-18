#!/usr/bin/env python3
"""
Test GR00T N1.7 checkpoint loading and dummy inference.

Run with:
    conda activate gr00t
    export LD_PRELOAD=$HOME/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2
    python3 test_groot_load.py
"""

import os
import sys
import time

# Fix nccl symbol conflict before any torch import
nccl_path = os.path.expanduser(
    "~/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2"
)
if os.path.exists(nccl_path):
    os.environ.setdefault("LD_PRELOAD", nccl_path)

import numpy as np
import torch

# Register OpenArm modality config before loading policy
sys.path.insert(0, os.path.expanduser("~/Isaac-GR00T/examples/OpenArm"))
import openarm_config  # noqa: F401 — side-effect: registers NEW_EMBODIMENT

from gr00t.policy.gr00t_policy import Gr00tPolicy

CHECKPOINT = os.path.expanduser("~/gr00t_checkpoints/checkpoint-1000")


def main():
    print("=" * 50)
    print("  GR00T N1.7 — Model Load Test")
    print("=" * 50)

    # 1. Load model
    print("\n[1/3] Loading checkpoint...")
    t0 = time.time()
    policy = Gr00tPolicy(
        embodiment_tag="new_embodiment",
        model_path=CHECKPOINT,
        device="cuda",
    )
    load_time = time.time() - t0
    vram_mb = torch.cuda.memory_allocated() / 1e6
    print(f"  ✅ Loaded in {load_time:.1f}s, VRAM: {vram_mb:.0f} MB")

    # 2. Print modality config
    print("\n[2/3] Modality config:")
    for name, cfg in policy.modality_configs.items():
        print(f"  {name}: keys={cfg.modality_keys}, horizon={len(cfg.delta_indices)}")

    # 3. Dummy inference
    print("\n[3/3] Running dummy inference...")
    observation = {
        "video": {
            "front": np.zeros((1, 1, 480, 640, 3), dtype=np.uint8),
            "wrist": np.zeros((1, 1, 480, 640, 3), dtype=np.uint8),
        },
        "state": {
            "single_arm": np.zeros((1, 1, 7), dtype=np.float32),
            "gripper": np.array([[[0.5]]], dtype=np.float32),
        },
        "language": {
            "annotation.human.task_description": [["Pick up the bottle"]],
        },
    }

    t0 = time.time()
    action, info = policy.get_action(observation)
    infer_time = time.time() - t0

    print(f"  Inference time: {infer_time:.2f}s")
    for key, val in action.items():
        print(f"  {key}: shape={val.shape}, dtype={val.dtype}")
        print(f"    first step: {val[0, 0]}")
        print(f"    last step:  {val[0, -1]}")

    vram_mb = torch.cuda.memory_allocated() / 1e6
    vram_total = torch.cuda.get_device_properties(0).total_memory / 1e6
    print(f"\n  VRAM: {vram_mb:.0f} / {vram_total:.0f} MB")
    print("\n✅ All checks passed!")


if __name__ == "__main__":
    main()
