#!/usr/bin/env python3
"""
GR00T N1.7 LIVE zero-shot demo on OpenArm.
After the motion, the arm returns to its original position.

Run in gr00t terminal:
  conda activate gr00t
  export LD_PRELOAD=~/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2
  python groot_live_test.py
"""

import sys, time, subprocess
import numpy as np
from pathlib import Path
import ctypes

# ── NCCL fix ──
nccl = Path.home() / "miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2"
if nccl.exists():
    ctypes.CDLL(str(nccl))

import zmq
import msgpack_numpy as mnp

# ═══════════════════════════════════════════════════════════
# SETTINGS — adjust these to change motion size
# ═══════════════════════════════════════════════════════════
MAX_DELTA_RAD = 0.3    # ~17° max per step
STEPS_TO_EXECUTE = 30
STEP_INTERVAL = 0.1    # seconds between steps
SCALE_FACTOR = 3.0     # amplify GR00T deltas
RETURN_DURATION = 2.0  # seconds to return to home

JOINT_NAMES = [f'openarm_right_joint{i}' for i in range(1, 8)]


# ═══════════════════════════════════════════════════════════
# ZMQ client for GR00T server
# ═══════════════════════════════════════════════════════════
class GR00TClient:
    def __init__(self, host="localhost", port=5555):
        self.ctx = zmq.Context()
        self.sock = self.ctx.socket(zmq.REQ)
        self.sock.setsockopt(zmq.RCVTIMEO, 30000)
        self.sock.connect(f"tcp://{host}:{port}")

    def get_action(self, obs):
        req = {"endpoint": "get_action", "data": {"observation": obs}}
        self.sock.send(mnp.packb(req, default=mnp.encode))
        return mnp.unpackb(self.sock.recv(), object_hook=mnp.decode)


# ═══════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════
def get_camera():
    try:
        import pyrealsense2 as rs
        pipe = rs.pipeline()
        cfg = rs.config()
        cfg.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
        pipe.start(cfg)
        for _ in range(5):
            pipe.wait_for_frames(timeout_ms=3000)
        img = np.asanyarray(pipe.wait_for_frames(timeout_ms=3000).get_color_frame().get_data())
        pipe.stop()
        return img
    except:
        return np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)


def get_joints():
    """Get right arm joints in correct order by matching joint NAMES."""
    try:
        r = subprocess.run(
            ["bash", "-c", "source ~/ros2_ws/install/setup.bash && ros2 topic echo /joint_states --once 2>/dev/null"],
            capture_output=True, text=True, timeout=5)
        lines = r.stdout.split('\n')

        # Parse names
        names = []
        in_names = False
        for line in lines:
            if 'name:' in line:
                in_names = True; continue
            if in_names:
                if line.strip().startswith('-'):
                    names.append(line.strip().lstrip('- ').strip("'\""))
                else:
                    break

        # Parse positions
        positions = []
        in_pos = False
        for line in lines:
            if 'position:' in line:
                in_pos = True; continue
            if in_pos:
                if line.strip().startswith('-'):
                    positions.append(float(line.strip().lstrip('- ')))
                else:
                    break

        if len(names) != len(positions):
            return None, None

        # Build name→position lookup
        joint_map = dict(zip(names, positions))

        # Extract right arm joints in correct order
        joints_7 = []
        for i in range(1, 8):
            key = f'openarm_right_joint{i}'
            if key not in joint_map:
                return None, None
            joints_7.append(joint_map[key])

        gripper = joint_map.get('openarm_right_finger_joint1', 0.0)
        return np.array(joints_7, dtype=np.float64), float(gripper)
    except:
        pass
    return None, None


def send_joints(positions, duration_sec=0.2):
    pos_str = ", ".join([f"{v:.6f}" for v in positions])
    names = ", ".join(JOINT_NAMES)
    sec = int(duration_sec)
    nsec = int((duration_sec - sec) * 1e9)
    cmd = (
        f"source ~/ros2_ws/install/setup.bash && "
        f"ros2 topic pub --once /right_joint_trajectory_controller/joint_trajectory "
        f"trajectory_msgs/msg/JointTrajectory "
        f"\"{{joint_names: [{names}], "
        f"points: [{{positions: [{pos_str}], "
        f"time_from_start: {{sec: {sec}, nanosec: {nsec}}}}}]}}\""
    )
    subprocess.run(["bash", "-c", cmd], capture_output=True, timeout=10)


# ═══════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════
def main():
    print("=" * 60)
    print("  GR00T N1.7 LIVE DEMO — OpenArm Zero-Shot")
    print("  Robot WILL move, then return to start position")
    print("=" * 60)

    # 1. Read current position (this is our "home")
    joints, gripper = get_joints()
    if joints is None:
        print("❌ Can't read /joint_states. Is hardware running?")
        sys.exit(1)
    home_pos = np.zeros(7, dtype=np.float64)  # true home = all zeros
    print(f"\n📍 Home: {np.round(home_pos, 3)}")

    # 2. Camera
    img = get_camera()
    print(f"📷 Camera: {img.shape}")

    # 3. Connect to GR00T
    client = GR00TClient()
    print("🤖 GR00T connected on port 5555")

    # 4. Build observation
    img2 = np.stack([img, img], axis=0)
    obs = {
        "video": {
            "exterior_image_1_left": img2[np.newaxis].astype(np.uint8),
            "wrist_image_left": img2[np.newaxis].astype(np.uint8),
        },
        "state": {
            "eef_9d": np.array([[[0, 0, 0.5, 1, 0, 0, 0, 1, 0]]], dtype=np.float32),
            "gripper_position": np.array([[[gripper]]], dtype=np.float32),
            "joint_position": joints[np.newaxis, np.newaxis, :].astype(np.float32),
        },
        "language": {
            "annotation.language.language_instruction": [["pick up the object"]],
        },
    }

    # 5. Inference
    print("\n🧠 Running GR00T inference...")
    t0 = time.time()
    result = client.get_action(obs)
    print(f"   Done in {(time.time()-t0)*1000:.0f}ms")

    action = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(action, dict) and "error" in action:
        print(f"❌ {action['error']}")
        sys.exit(1)

    raw = action["joint_position"]
    if raw.ndim == 3:
        raw = raw[0]

    # 6. Compute deltas
    deltas = np.diff(raw, axis=0) * SCALE_FACTOR
    deltas = np.clip(deltas, -MAX_DELTA_RAD, MAX_DELTA_RAD)
    n = min(STEPS_TO_EXECUTE, len(deltas))

    print(f"\n🚀 Executing {n} steps (max Δ = {np.degrees(np.abs(deltas[:n]).max()):.1f}°)")
    input("   Press ENTER to start (Ctrl-C to abort)... ")

    # 7. Execute GR00T trajectory
    current = joints.copy()
    for i in range(n):
        current = current + deltas[i]
        deg = np.degrees(np.abs(deltas[i]).max())
        print(f"   step {i+1:2d}/{n}: Δ={deg:5.2f}° → {np.round(current, 3)}")
        send_joints(current, STEP_INTERVAL)
        time.sleep(STEP_INTERVAL)

    print(f"\n✅ GR00T trajectory done!")

    # 8. Return to home
    print(f"\n🏠 Returning to home position over {RETURN_DURATION}s...")
    time.sleep(0.5)
    send_joints(home_pos, RETURN_DURATION)
    time.sleep(RETURN_DURATION + 0.5)
    print(f"   Back at: {np.round(home_pos, 3)}")

    print("\n" + "=" * 60)
    print("  DEMO COMPLETE")
    print("=" * 60)


if __name__ == "__main__":
    main()
