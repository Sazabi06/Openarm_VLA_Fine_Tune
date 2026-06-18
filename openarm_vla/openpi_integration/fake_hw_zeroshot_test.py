#!/usr/bin/env python3
"""
Pi0.5 Zero-Shot Test on FAKE HARDWARE (RViz only, no real motors).

This script:
1. Moves the arm(s) to the community's baseline "ready to pick" pose
2. Runs the Pi0.5 model in a loop
3. Sends predicted actions to the fake hardware trajectory controllers
4. You watch the robot move in RViz

Usage:
    # Terminal 1: Already running
    ros2 launch openarm_bringup openarm.bimanual.launch.py use_fake_hardware:=true

    # Terminal 2: Run this script
    cd ~/openpi
    source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
    uv run python scripts/fake_hw_zeroshot_test.py \
        --task "Pick up the object from the table" \
        --arm right
"""

import argparse
import logging
import signal
import threading
import time

import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from builtin_interfaces.msg import Duration

from openpi.training import config as _config
from openpi.policies import policy_config as _policy_config

# Community baseline pose (model_pred: what model predicts from zero)
BASELINE_RIGHT = [0.254, 0.066, -0.110, 1.275, 0.069, -0.025, -0.802]
BASELINE_LEFT  = [-0.259, -0.052,  0.038, 1.171, -0.156, -0.061, 0.979]

RIGHT_NAMES = [f"openarm_right_joint{i}" for i in range(1, 8)]
LEFT_NAMES = [f"openarm_left_joint{i}" for i in range(1, 8)]


class FakeHWTestNode(Node):
    def __init__(self, arm_mode):
        super().__init__("fake_hw_zeroshot")
        self.arm_mode = arm_mode
        self._joints = {}
        self._lock = threading.Lock()

        self.create_subscription(
            JointState, "/joint_states", self._joint_cb,
            QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                       history=HistoryPolicy.KEEP_LAST, depth=1),
        )
        self.right_pub = self.create_publisher(
            JointTrajectory, "/right_joint_trajectory_controller/joint_trajectory", 10)
        if arm_mode == "both":
            self.left_pub = self.create_publisher(
                JointTrajectory, "/left_joint_trajectory_controller/joint_trajectory", 10)

    def _joint_cb(self, msg):
        with self._lock:
            for n, p in zip(msg.name, msg.position):
                self._joints[n] = p

    def get_state_16d(self):
        with self._lock:
            if not self._joints:
                return None
            s = np.zeros(16, dtype=np.float32)
            for i in range(7):
                s[i] = self._joints.get(f"openarm_left_joint{i+1}", 0.0)
            s[7] = self._joints.get("openarm_left_finger_joint1", 0.0)
            for i in range(7):
                s[8+i] = self._joints.get(f"openarm_right_joint{i+1}", 0.0)
            s[15] = self._joints.get("openarm_right_finger_joint1", 0.0)
            return s

    def send_trajectory(self, names, positions, duration_s=0.1):
        msg = JointTrajectory()
        msg.joint_names = names
        pt = JointTrajectoryPoint()
        pt.positions = positions.tolist() if hasattr(positions, 'tolist') else list(positions)
        pt.time_from_start = Duration(sec=int(duration_s), nanosec=int((duration_s % 1) * 1e9))
        msg.points = [pt]
        if "right" in names[0]:
            self.right_pub.publish(msg)
        else:
            self.left_pub.publish(msg)

    def move_to_baseline(self, duration_s=3.0):
        """Move arms to community baseline pose."""
        logger.info(f"Moving RIGHT arm to baseline (elbow up, wrist ready)...")
        self.send_trajectory(RIGHT_NAMES, BASELINE_RIGHT, duration_s)
        if self.arm_mode == "both":
            logger.info(f"Moving LEFT arm to baseline...")
            self.send_trajectory(LEFT_NAMES, BASELINE_LEFT, duration_s)


def run_test(args):
    rclpy.init()
    node = FakeHWTestNode(args.arm)

    spin_thread = threading.Thread(target=lambda: rclpy.spin(node), daemon=True)
    spin_thread.start()

    # Wait for joint states
    logger.info("Waiting for /joint_states...")
    while node.get_state_16d() is None:
        time.sleep(0.1)
    logger.info("✅ Joint states received")

    # Step 1: Move to baseline pose
    logger.info("=" * 60)
    logger.info("STEP 1: Moving to community baseline pose")
    logger.info("=" * 60)
    node.move_to_baseline(duration_s=3.0)
    time.sleep(4.0)  # Wait for motion to complete

    state = node.get_state_16d()
    logger.info(f"Current state after baseline move:")
    labels = ['L_J1','L_J2','L_J3','L_J4','L_J5','L_J6','L_J7','L_Gr',
              'R_J1','R_J2','R_J3','R_J4','R_J5','R_J6','R_J7','R_Gr']
    for i, (l, v) in enumerate(zip(labels, state)):
        logger.info(f"  {l}: {v:+.4f} rad ({v*180/3.14159:+.1f}°)")

    # Step 2: Load model
    logger.info("=" * 60)
    logger.info("STEP 2: Loading Pi0.5 model")
    logger.info("=" * 60)
    train_config = _config.get_config("pi05_openarm")
    policy = _policy_config.create_trained_policy(
        train_config,
        args.checkpoint_dir,
        default_prompt=args.task,
    )
    logger.info("✅ Pi0.5 loaded!")
    logger.info(f"Task: {args.task}")

    # Step 3: Run inference loop
    logger.info("=" * 60)
    logger.info("STEP 3: Running zero-shot inference on FAKE HARDWARE")
    logger.info(f"Arm mode: {args.arm}")
    logger.info("Watch RViz for robot motion!")
    logger.info("Press Ctrl+C to stop")
    logger.info("=" * 60)

    # Synthetic images (CHW format for OpenArmInputs transform)
    # Gray images — the model gets no visual info but will act on joint state
    fake_head = np.full((3, 480, 640), 128, dtype=np.uint8)
    fake_wrist_l = np.full((3, 480, 640), 128, dtype=np.uint8)
    fake_wrist_r = np.full((3, 480, 640), 128, dtype=np.uint8)

    e_stop = [False]
    def sig_handler(s, f):
        e_stop[0] = True
    signal.signal(signal.SIGINT, sig_handler)

    # EMA state
    ema_action = None
    max_delta = args.max_delta  # rad per step
    ema_alpha = 0.4
    frame = 0

    try:
        while frame < args.max_steps and not e_stop[0]:
            t0 = time.perf_counter()

            state = node.get_state_16d()
            if state is None:
                time.sleep(0.01)
                continue

            obs = {
                "state": state,
                "head": fake_head,
                "wrist_left": fake_wrist_l,
                "wrist_right": fake_wrist_r,
            }

            result = policy.infer(obs)
            raw = np.asarray(result["actions"])
            if raw.ndim > 1:
                raw = raw[0]  # First step of horizon

            # EMA smoothing
            if ema_action is None:
                ema_action = raw.copy()
            else:
                ema_action = ema_alpha * raw + (1 - ema_alpha) * ema_action

            # Clamp delta
            delta = ema_action - state
            delta = np.clip(delta, -max_delta, max_delta)
            target = state + delta

            # Log every 5th frame
            if frame % 5 == 0:
                r_delta = delta[8:15]
                l_delta = delta[0:7]
                logger.info(
                    f"[{frame:04d}] R-arm Δ: [{', '.join(f'{d:+.4f}' for d in r_delta)}]"
                )
                if args.arm == "both":
                    logger.info(
                        f"        L-arm Δ: [{', '.join(f'{d:+.4f}' for d in l_delta)}]"
                    )

            # Send commands
            node.send_trajectory(RIGHT_NAMES, target[8:15], 0.1)
            if args.arm == "both":
                node.send_trajectory(LEFT_NAMES, target[0:7], 0.1)

            frame += 1

            # Maintain frequency
            elapsed = time.perf_counter() - t0
            sleep = (1.0 / args.fps) - elapsed
            if sleep > 0:
                time.sleep(sleep)

    finally:
        logger.info(f"Stopped after {frame} frames")
        # Print final state
        final = node.get_state_16d()
        if final is not None:
            logger.info("Final state:")
            for i, (l, v) in enumerate(zip(labels, final)):
                logger.info(f"  {l}: {v:+.4f} rad ({v*180/3.14159:+.1f}°)")
        node.destroy_node()
        rclpy.shutdown()


def main():
    p = argparse.ArgumentParser(description="Pi0.5 Fake HW Zero-Shot Test")
    p.add_argument("--task", type=str, default="Pick up the object from the table")
    p.add_argument("--arm", choices=["right", "both"], default="right")
    p.add_argument("--checkpoint-dir", default="./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000")
    p.add_argument("--fps", type=float, default=5.0)
    p.add_argument("--max-delta", type=float, default=0.05, help="Max joint change per step (rad)")
    p.add_argument("--max-steps", type=int, default=500)
    args = p.parse_args()
    run_test(args)

if __name__ == "__main__":
    main()
