#!/usr/bin/env python3
"""
Pi0.5 Zero-Shot Client for FAKE HARDWARE.

Uses the openpi-client library to talk to the policy server.

3 TERMINALS NEEDED:

    # Terminal 1: Fake hardware (already running)
    ros2 launch openarm_bringup openarm.bimanual.launch.py use_fake_hardware:=true

    # Terminal 2: Policy server
    cd ~/openpi && uv run python scripts/serve_policy.py \
        --default-prompt="Pick up the object from the table" \
        policy:checkpoint \
        --policy.config=pi05_openarm \
        --policy.dir=./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000

    # Terminal 3: Start cameras (optional, but highly recommended)
    ros2 launch openarm_vision camera_bringup.launch.py

    # Terminal 4: This client
    source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
    python3 ~/openpi/scripts/fake_hw_client.py --arm right --max-steps 200
"""

import argparse
import logging
import signal
import sys
import threading
import time

import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import JointState, Image
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from builtin_interfaces.msg import Duration

# Add openpi-client to path for the msgpack_numpy helper
sys.path.insert(0, "/home/user/openpi/packages/openpi-client/src")
from openpi_client import websocket_client_policy as _wcp

# Community baseline: "model_pred" pose (what model wants from zero state)
BASELINE_RIGHT = [0.254, 0.066, -0.110, 1.275, 0.069, -0.025, -0.802]
BASELINE_LEFT  = [-0.259, -0.052,  0.038, 1.171, -0.156, -0.061, 0.979]

RIGHT_NAMES = [f"openarm_right_joint{i}" for i in range(1, 8)]
LEFT_NAMES  = [f"openarm_left_joint{i}" for i in range(1, 8)]


class RobotNode(Node):
    def __init__(self, arm_mode):
        super().__init__("zeroshot_client")
        self.arm_mode = arm_mode
        self._joints = {}
        self._images = {"head": None, "wrist_left": None, "wrist_right": None}
        self._lock = threading.Lock()

        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                         history=HistoryPolicy.KEEP_LAST, depth=1)

        self.create_subscription(JointState, "/joint_states", self._joint_cb, qos)
        
        # Camera subscriptions
        self.create_subscription(Image, "/camera/camera/color/image_raw", 
                                 lambda msg: self._image_cb(msg, "head"), qos)
        self.create_subscription(Image, "/right_wrist_camera/color/image_raw", 
                                 lambda msg: self._image_cb(msg, "wrist_right"), qos)
        if arm_mode == "both":
            self.create_subscription(Image, "/left_wrist_camera/color/image_raw", 
                                     lambda msg: self._image_cb(msg, "wrist_left"), qos)

        self.right_pub = self.create_publisher(
            JointTrajectory, "/right_joint_trajectory_controller/joint_trajectory", 10)
        if arm_mode == "both":
            self.left_pub = self.create_publisher(
                JointTrajectory, "/left_joint_trajectory_controller/joint_trajectory", 10)

    def _joint_cb(self, msg):
        with self._lock:
            for n, p in zip(msg.name, msg.position):
                self._joints[n] = p

    def _image_cb(self, msg, cam_name):
        try:
            if msg.encoding in ('rgb8', 'bgr8', 'rgba8'):
                img = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, -1)
                if msg.encoding == 'bgr8':
                    img = img[:, :, ::-1]
                elif msg.encoding == 'rgba8':
                    img = img[:, :, :3]
                with self._lock:
                    self._images[cam_name] = img.copy()
        except Exception as e:
            logger.warning(f"Image error ({cam_name}): {e}")

    def get_state_16d(self):
        with self._lock:
            if not self._joints:
                return None
            s = np.zeros(16, dtype=np.float32)
            for i in range(7):
                s[i]   = self._joints.get(f"openarm_left_joint{i+1}", 0.0)
            s[7] = self._joints.get("openarm_left_finger_joint1", 0.0)
            for i in range(7):
                s[8+i] = self._joints.get(f"openarm_right_joint{i+1}", 0.0)
            s[15] = self._joints.get("openarm_right_finger_joint1", 0.0)
            return s

    def send_traj(self, names, positions, dur=0.1):
        msg = JointTrajectory()
        msg.joint_names = names
        pt = JointTrajectoryPoint()
        pt.positions = [float(p) for p in positions]
        pt.time_from_start = Duration(sec=int(dur), nanosec=int((dur % 1) * 1e9))
        msg.points = [pt]
        if "right" in names[0]:
            self.right_pub.publish(msg)
        else:
            self.left_pub.publish(msg)

    def move_to_baseline(self, dur=3.0):
        logger.info("Moving RIGHT arm to baseline (elbow up, wrist ready)...")
        self.send_traj(RIGHT_NAMES, BASELINE_RIGHT, dur)
        if self.arm_mode == "both":
            logger.info("Moving LEFT arm to baseline...")
            self.send_traj(LEFT_NAMES, BASELINE_LEFT, dur)


def run(args):
    rclpy.init()
    node = RobotNode(args.arm)
    spin_thread = threading.Thread(target=lambda: rclpy.spin(node), daemon=True)
    spin_thread.start()

    # Wait for joints
    logger.info("Waiting for /joint_states...")
    while node.get_state_16d() is None:
        time.sleep(0.1)
    logger.info("✅ Joint states OK")

    # Step 1: Move to baseline
    logger.info("=" * 60)
    logger.info("STEP 1: Moving to baseline pose")
    node.move_to_baseline(3.0)
    time.sleep(4.0)
    state = node.get_state_16d()
    logger.info(f"R-arm at: [{', '.join(f'{v:+.3f}' for v in state[8:15])}]")

    # Step 2: Connect to server
    logger.info("=" * 60)
    logger.info(f"STEP 2: Connecting to policy server at {args.host}:{args.port}...")
    policy = _wcp.WebsocketClientPolicy(host=args.host, port=args.port)
    logger.info("✅ Connected!")

    # Step 3: Inference loop
    logger.info("=" * 60)
    logger.info(f"STEP 3: Zero-shot inference | arm={args.arm} | fps={args.fps}")
    logger.info("Watch RViz! Ctrl+C to stop.")
    logger.info("=" * 60)

    # Image buffers (fallback to gray if no camera)
    fake_img = np.full((480, 640, 3), 128, dtype=np.uint8)

    e_stop = [False]
    signal.signal(signal.SIGINT, lambda s, f: e_stop.__setitem__(0, True))

    ema_action = None
    frame = 0

    logger.info("Starting inference loop...")
    if node._images["head"] is None:
        logger.warning("No camera data received yet. Will use gray placeholders if none arrive.")

    try:
        while frame < args.max_steps and not e_stop[0]:
            t0 = time.perf_counter()

            state = node.get_state_16d()
            if state is None:
                time.sleep(0.01)
                continue

            # Get images (use real if available, else gray)
            with node._lock:
                head_img = node._images["head"] if node._images["head"] is not None else fake_img
                wrist_r_img = node._images["wrist_right"] if node._images["wrist_right"] is not None else fake_img
                wrist_l_img = node._images["wrist_left"] if node._images["wrist_left"] is not None else fake_img

            # Transpose from HWC to CHW because OpenArmInputs transform expects dataset format
            head_img = np.transpose(head_img, (2, 0, 1))
            wrist_r_img = np.transpose(wrist_r_img, (2, 0, 1))
            wrist_l_img = np.transpose(wrist_l_img, (2, 0, 1))

            # Build observation (numpy arrays — msgpack_numpy handles serialization)
            obs = {
                "state": state,
                "head": head_img,
                "wrist_left": wrist_l_img,
                "wrist_right": wrist_r_img,
            }

            # Infer via websocket
            result = policy.infer(obs)
            raw = np.asarray(result["actions"], dtype=np.float32)
            if raw.ndim > 1:
                raw = raw[0]

            # EMA smoothing
            if ema_action is None:
                ema_action = raw.copy()
            else:
                ema_action = args.ema * raw + (1 - args.ema) * ema_action

            # Clamp delta per step
            delta = ema_action - state
            delta = np.clip(delta, -args.max_delta, args.max_delta)
            target = state + delta

            if frame % 5 == 0:
                r_d = delta[8:15]
                logger.info(f"[{frame:04d}] R Δ: [{', '.join(f'{d:+.4f}' for d in r_d)}]")
                if args.arm == "both":
                    l_d = delta[0:7]
                    logger.info(f"        L Δ: [{', '.join(f'{d:+.4f}' for d in l_d)}]")

            node.send_traj(RIGHT_NAMES, target[8:15], 0.1)
            if args.arm == "both":
                node.send_traj(LEFT_NAMES, target[0:7], 0.1)

            frame += 1
            elapsed = time.perf_counter() - t0
            sleep = (1.0 / args.fps) - elapsed
            if sleep > 0:
                time.sleep(sleep)

    finally:
        logger.info(f"Stopped after {frame} frames")
        final = node.get_state_16d()
        if final is not None:
            logger.info(f"Final R-arm: [{', '.join(f'{v:+.3f}' for v in final[8:15])}]")
        node.destroy_node()
        rclpy.shutdown()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--arm", choices=["right", "both"], default="right")
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--fps", type=float, default=5.0)
    p.add_argument("--max-delta", type=float, default=0.05)
    p.add_argument("--ema", type=float, default=0.4)
    p.add_argument("--max-steps", type=int, default=200)
    args = p.parse_args()
    run(args)

if __name__ == "__main__":
    main()
