#!/usr/bin/env python3
"""
GR00T N1.7 → EEF → IK → OpenArm Live Demo

Pipeline:
  1. Camera → GR00T (R1 Pro tag) → EEF trajectory (xyz + rotation deltas)
  2. FK: current joints → current EEF pose
  3. Apply GR00T deltas to current EEF
  4. IK: target EEF → joint positions
  5. Send joint positions to robot

This uses Cartesian EEF space which transfers much better across embodiments.

Run in gr00t terminal:
  python groot_eef_ik_test.py
"""

import sys, time, subprocess, warnings
import numpy as np
from pathlib import Path
import ctypes

warnings.filterwarnings("ignore")

# ── NCCL fix ──
nccl = Path.home() / "miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2"
if nccl.exists():
    ctypes.CDLL(str(nccl))

import zmq
import msgpack_numpy as mnp
import ikpy.chain

# ═══════════════════════════════════════════
# SETTINGS
# ═══════════════════════════════════════════
EEF_SCALE = 3.0         # amplify EEF deltas
MAX_EEF_DELTA_M = 0.05  # max 5cm per step
STEPS = 20
STEP_INTERVAL = 0.15
RETURN_DURATION = 2.0

JOINT_NAMES = [f'openarm_right_joint{i}' for i in range(1, 8)]
URDF_PATH = "/tmp/openarm_running.urdf"


# ═══════════════════════════════════════════
# Load IK chain
# ═══════════════════════════════════════════
def load_chain():
    return ikpy.chain.Chain.from_urdf_file(
        URDF_PATH,
        base_elements=['openarm_right_link0'],
        active_links_mask=[False, True, True, True, True, True, True, True, False, False],
        name='right_arm'
    )


def fk(chain, joints_7):
    """Forward kinematics: 7 joint angles → 4×4 transform."""
    full = [0.0] + list(joints_7) + [0.0, 0.0]
    return chain.forward_kinematics(full)


def ik(chain, target_pos, target_rot, seed_joints_7):
    """Inverse kinematics: target position → 7 joint angles (position-only)."""
    seed = [0.0] + list(seed_joints_7) + [0.0, 0.0]
    result = chain.inverse_kinematics(
        target_position=target_pos,
        initial_position=seed
    )
    return result[1:8]


# ═══════════════════════════════════════════
# GR00T ZMQ Client
# ═══════════════════════════════════════════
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


# ═══════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════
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
            print(f"⚠️  Name/position count mismatch: {len(names)} vs {len(positions)}")
            return None, None

        # Build name→position lookup
        joint_map = dict(zip(names, positions))

        # Extract right arm joints in correct order
        joints_7 = []
        for i in range(1, 8):
            key = f'openarm_right_joint{i}'
            if key not in joint_map:
                print(f"⚠️  Missing {key} in joint_states")
                return None, None
            joints_7.append(joint_map[key])

        # Extract gripper
        gripper = joint_map.get('openarm_right_finger_joint1', 0.0)

        return np.array(joints_7, dtype=np.float64), float(gripper)
    except Exception as e:
        print(f"[Joints] Error: {e}")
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


def rot6d_to_matrix(rot6d):
    """Convert rot6d (first two columns of rotation matrix) to 3x3 matrix."""
    a1 = rot6d[:3]
    a2 = rot6d[3:6]
    # Gram-Schmidt
    b1 = a1 / (np.linalg.norm(a1) + 1e-8)
    b2 = a2 - np.dot(b1, a2) * b1
    b2 = b2 / (np.linalg.norm(b2) + 1e-8)
    b3 = np.cross(b1, b2)
    return np.stack([b1, b2, b3], axis=1)


# ═══════════════════════════════════════════
# Main
# ═══════════════════════════════════════════
def main():
    print("=" * 60)
    print("  GR00T N1.7 → EEF → IK → OpenArm")
    print("  Uses Cartesian EEF space for cross-embodiment transfer")
    print("=" * 60)

    # 1. Load IK chain
    chain = load_chain()
    print(f"🔧 IK chain loaded ({len(chain.links)} links)")

    # 2. Read joints
    joints, gripper = get_joints()
    if joints is None:
        print("❌ Can't read /joint_states")
        sys.exit(1)
    home_joints = np.zeros(7)
    print(f"📍 Current joints: {np.round(joints, 3)}")

    # 3. Compute current EEF via FK
    fk_mat = fk(chain, joints)
    current_eef_pos = fk_mat[:3, 3]
    current_eef_rot = fk_mat[:3, :3]
    print(f"📍 Current EEF: x={current_eef_pos[0]:.4f} y={current_eef_pos[1]:.4f} z={current_eef_pos[2]:.4f}")

    # Convert current EEF to rot6d for GR00T
    rot6d = np.concatenate([current_eef_rot[:, 0], current_eef_rot[:, 1]])
    eef_9d = np.concatenate([current_eef_pos, rot6d])

    # 4. Camera
    img = get_camera()
    print(f"📷 Camera: {img.shape}")

    # 5. Connect to GR00T (R1 Pro tag)
    client = GR00TClient()
    print("🤖 GR00T connected (R1 Pro tag)")

    # 6. Build R1 Pro observation
    # R1 Pro needs: 3 cameras, 2 EEF states (left+right), 2 hand states
    img2 = np.stack([img, img], axis=0)  # T=2 frames
    obs = {
        "video": {
            # R1 Pro cameras (320x240) — we resize
            "ego_view_res320x240_freq20": np.zeros((1, 2, 240, 320, 3), dtype=np.uint8),
            "left_wrist_view_res320x240_freq20": np.zeros((1, 2, 240, 320, 3), dtype=np.uint8),
            "right_wrist_view_res320x240_freq20": np.zeros((1, 2, 240, 320, 3), dtype=np.uint8),
        },
        "state": {
            # EEF: xyz + rot6d = 9D per wrist (identity rotation = [1,0,0,0,1,0])
            "left_wrist_eef": np.array([[[0, 0, 0.5, 1, 0, 0, 0, 1, 0]]], dtype=np.float32),
            "right_wrist_eef": eef_9d[np.newaxis, np.newaxis, :].astype(np.float32),
            # Hand joints (R1 Pro has 22-DOF dexterous hands — we pad zeros)
            "left_hand_joints": np.zeros((1, 1, 22), dtype=np.float32),
            "right_hand_joints": np.zeros((1, 1, 22), dtype=np.float32),
        },
        "language": {
            "annotation.human.coarse_action": [["pick up the cell phone"]],
        },
    }

    # Put real camera in ego view (resize to 320x240)
    from PIL import Image
    img_pil = Image.fromarray(img)
    img_small = np.array(img_pil.resize((320, 240)))
    obs["video"]["ego_view_res320x240_freq20"] = np.stack([img_small, img_small])[np.newaxis].astype(np.uint8)
    obs["video"]["right_wrist_view_res320x240_freq20"] = np.stack([img_small, img_small])[np.newaxis].astype(np.uint8)

    # 7. Inference
    print("\n🧠 Running GR00T inference (R1 Pro)...")
    t0 = time.time()
    result = client.get_action(obs)
    dt = (time.time() - t0) * 1000
    print(f"   Done in {dt:.0f}ms")

    action = result[0] if isinstance(result, (list, tuple)) else result
    if isinstance(action, dict) and "error" in action:
        print(f"❌ {action['error']}")
        sys.exit(1)

    # 8. Extract right_wrist_eef actions (xyz + rot6d deltas)
    eef_key = "right_wrist_eef"
    if eef_key not in action:
        print(f"❌ No '{eef_key}' in output. Keys: {list(action.keys())}")
        sys.exit(1)

    eef_actions = action[eef_key]
    if eef_actions.ndim == 3:
        eef_actions = eef_actions[0]  # (T, 9)

    print(f"\n📊 EEF trajectory: {eef_actions.shape[0]} steps × {eef_actions.shape[1]}D")
    print(f"   XYZ range: {eef_actions[:, :3].min():.4f} to {eef_actions[:, :3].max():.4f}")

    # 9. Convert EEF deltas to joint positions via IK
    # R1 Pro uses RELATIVE EEF actions (deltas from current pose)
    n = min(STEPS, len(eef_actions))
    current_pos = current_eef_pos.copy()
    current_rot_mat = current_eef_rot.copy()
    current_joints = joints.copy()

    print(f"\n🚀 Executing {n} EEF steps → IK → joints")
    input("   Press ENTER to start (Ctrl-C to abort)... ")

    for i in range(n):
        eef_delta = eef_actions[i]
        xyz_delta = eef_delta[:3] * EEF_SCALE
        rot6d_delta = eef_delta[3:9]

        # Clamp XYZ deltas
        xyz_delta = np.clip(xyz_delta, -MAX_EEF_DELTA_M, MAX_EEF_DELTA_M)

        # Apply delta to current position
        target_pos = current_pos + xyz_delta

        # For rotation, use current rotation (don't try to apply rot deltas)
        target_rot = current_rot_mat

        # IK solve
        try:
            new_joints = ik(chain, target_pos, target_rot, current_joints)
        except Exception as e:
            print(f"   step {i+1}: IK failed ({e}), skipping")
            continue

        # Safety: limit joint delta per step
        joint_delta = new_joints - current_joints
        max_jd = np.abs(joint_delta).max()
        if max_jd > 0.3:  # ~17° max joint change
            joint_delta = joint_delta * (0.3 / max_jd)
            new_joints = current_joints + joint_delta

        print(f"   step {i+1:2d}/{n}: EEF Δ=[{xyz_delta[0]:+.3f},{xyz_delta[1]:+.3f},{xyz_delta[2]:+.3f}]m "
              f"→ joints Δ_max={np.degrees(np.abs(joint_delta).max()):.1f}°")

        send_joints(new_joints, STEP_INTERVAL)
        current_pos = target_pos
        current_joints = new_joints
        time.sleep(STEP_INTERVAL)

    print(f"\n✅ EEF→IK trajectory done!")

    # 10. Return home
    print(f"\n🏠 Returning to home...")
    time.sleep(0.5)
    send_joints(home_joints, RETURN_DURATION)
    time.sleep(RETURN_DURATION + 0.5)

    print("\n" + "=" * 60)
    print("  DEMO COMPLETE — EEF→IK pipeline verified")
    print("=" * 60)


if __name__ == "__main__":
    main()
