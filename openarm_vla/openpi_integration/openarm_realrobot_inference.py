#!/usr/bin/env python3
"""
OpenArm Pi0.5 Zero-Shot Inference on REAL Robot.

This script runs the community-finetuned Pi0.5 model on the real OpenArm hardware.
It connects to the live ROS2 topics and sends predicted actions through the
compliance controller for safe execution.

Safety features:
  - Action clamping (max delta per step)
  - EMA smoothing
  - E-stop on Ctrl+C (holds current position)
  - Dry-run mode (prints actions without sending)

Usage:
    # Terminal 1: Launch robot
    ros2 launch openarm_bringup openarm.bimanual.launch.py

    # Terminal 2: Launch cameras
    ros2 launch openarm_vision camera_bringup.launch.py

    # Terminal 3: Run inference (dry-run first!)
    cd ~/openpi
    uv run python scripts/openarm_realrobot_inference.py \
        --task "Pick up the object" \
        --dry-run

    # Terminal 3: Live mode (after verifying dry-run is reasonable)
    uv run python scripts/openarm_realrobot_inference.py \
        --task "Pick up the object" \
        --arm right
"""

import argparse
import logging
import signal
import threading
import time
from dataclasses import dataclass, field

import numpy as np

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ROS2 imports
try:
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
    from sensor_msgs.msg import Image, JointState
    from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
    from builtin_interfaces.msg import Duration
except ImportError:
    logger.error("ROS2 not found. Run: source /opt/ros/humble/setup.bash")
    raise

# OpenPI imports
try:
    from openpi.policies import policy_config as _policy_config
    from openpi.training import config as _config
except ImportError:
    logger.error("OpenPI not found. Are you in the openpi venv?")
    raise


@dataclass
class RealRobotConfig:
    """Configuration for real robot inference."""

    # Which arm to use (right_arm has no reflect issues)
    arm: str = "right"  # "right" or "both"

    # Camera ROS2 topics (real hardware)
    camera_topics: dict = field(default_factory=lambda: {
        "head": "/camera/color/image_raw",           # Head D435i
        "wrist_right": "/right_wrist/color/image_raw",  # Right wrist D405
    })

    # Joint state/command topics
    joint_state_topic: str = "/joint_states"

    # Model config
    checkpoint_dir: str = "./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000"
    config_name: str = "pi05_openarm"

    # Safety
    max_delta_rad: float = 0.05      # Max joint change per step (rad)
    ema_alpha: float = 0.3           # EMA smoothing (0=no change, 1=raw)
    action_frequency: float = 10.0   # Hz
    max_steps: int = 3000            # ~5 min at 10 Hz
    dry_run: bool = True             # Print only, don't send


# Right arm joint names in ROS2
RIGHT_JOINT_NAMES = [
    "openarm_right_joint1", "openarm_right_joint2", "openarm_right_joint3",
    "openarm_right_joint4", "openarm_right_joint5", "openarm_right_joint6",
    "openarm_right_joint7",
]
LEFT_JOINT_NAMES = [
    "openarm_left_joint1", "openarm_left_joint2", "openarm_left_joint3",
    "openarm_left_joint4", "openarm_left_joint5", "openarm_left_joint6",
    "openarm_left_joint7",
]


class RealRobotNode(Node):
    """ROS2 node for real robot inference."""

    def __init__(self, config: RealRobotConfig):
        super().__init__("pi05_realrobot_inference")
        self.config = config

        sensor_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
        )

        self._images = {name: None for name in config.camera_topics}
        self._joint_positions = {}  # name -> position
        self._lock = threading.Lock()

        # Subscribe to cameras
        for cam_name, topic in config.camera_topics.items():
            self.create_subscription(
                Image, topic,
                lambda msg, name=cam_name: self._image_cb(msg, name),
                sensor_qos,
            )
            self.get_logger().info(f"Camera sub: {topic} -> {cam_name}")

        # Subscribe to joint states
        self.create_subscription(
            JointState, config.joint_state_topic,
            self._joint_cb, sensor_qos,
        )

        # Publisher for joint trajectory (right arm)
        self.right_traj_pub = self.create_publisher(
            JointTrajectory,
            "/right_joint_trajectory_controller/joint_trajectory",
            10,
        )
        if config.arm == "both":
            self.left_traj_pub = self.create_publisher(
                JointTrajectory,
                "/left_joint_trajectory_controller/joint_trajectory",
                10,
            )

    def _image_cb(self, msg: Image, cam_name: str):
        try:
            if msg.encoding in ('rgb8',):
                img = np.frombuffer(msg.data, dtype=np.uint8).reshape(
                    msg.height, msg.width, 3)
            elif msg.encoding in ('bgr8',):
                img = np.frombuffer(msg.data, dtype=np.uint8).reshape(
                    msg.height, msg.width, 3)[:, :, ::-1]
            elif msg.encoding in ('rgba8',):
                img = np.frombuffer(msg.data, dtype=np.uint8).reshape(
                    msg.height, msg.width, 4)[:, :, :3]
            else:
                return
            with self._lock:
                self._images[cam_name] = img.copy()
        except Exception as e:
            self.get_logger().warning(f"Image error ({cam_name}): {e}")

    def _joint_cb(self, msg: JointState):
        with self._lock:
            for name, pos in zip(msg.name, msg.position):
                self._joint_positions[name] = pos

    def get_state_16d(self) -> np.ndarray | None:
        """Build 16D state from current joint readings."""
        with self._lock:
            if not self._joint_positions:
                return None

            state = np.zeros(16, dtype=np.float32)

            # Left arm [0:7] + gripper [7]
            for i in range(7):
                jn = f"openarm_left_joint{i+1}"
                state[i] = self._joint_positions.get(jn, 0.0)
            state[7] = self._joint_positions.get("openarm_left_finger_joint1", 0.0)

            # Right arm [8:15] + gripper [15]
            for i in range(7):
                jn = f"openarm_right_joint{i+1}"
                state[8 + i] = self._joint_positions.get(jn, 0.0)
            state[15] = self._joint_positions.get("openarm_right_finger_joint1", 0.0)

            return state

    def get_images(self) -> dict | None:
        with self._lock:
            if any(v is None for v in self._images.values()):
                return None
            return {k: v.copy() for k, v in self._images.items()}

    def send_right_arm_action(self, joint_positions_7: np.ndarray):
        """Send position command to right arm via trajectory controller."""
        msg = JointTrajectory()
        msg.joint_names = RIGHT_JOINT_NAMES
        point = JointTrajectoryPoint()
        point.positions = joint_positions_7.tolist()
        point.time_from_start = Duration(sec=0, nanosec=int(0.1 * 1e9))
        msg.points = [point]
        self.right_traj_pub.publish(msg)

    def send_left_arm_action(self, joint_positions_7: np.ndarray):
        """Send position command to left arm via trajectory controller."""
        if self.config.arm != "both":
            return
        msg = JointTrajectory()
        msg.joint_names = LEFT_JOINT_NAMES
        point = JointTrajectoryPoint()
        point.positions = joint_positions_7.tolist()
        point.time_from_start = Duration(sec=0, nanosec=int(0.1 * 1e9))
        msg.points = [point]
        self.left_traj_pub.publish(msg)


def run_inference(config: RealRobotConfig, task: str):
    """Main inference loop."""
    rclpy.init()
    node = RealRobotNode(config)

    # Spin ROS2 in background
    spin_thread = threading.Thread(target=lambda: rclpy.spin(node), daemon=True)
    spin_thread.start()

    # Load policy
    logger.info(f"Loading Pi0.5 policy from: {config.checkpoint_dir}")
    train_config = _config.get_config(config.config_name)
    policy = _policy_config.create_trained_policy(
        train_config,
        config.checkpoint_dir,
        default_prompt=task,
    )
    logger.info("✅ Policy loaded!")
    logger.info(f"Task: {task}")
    logger.info(f"Mode: {'DRY RUN' if config.dry_run else '🔴 LIVE'}")
    logger.info(f"Arm: {config.arm}")

    # Wait for data
    logger.info("Waiting for joint states...")
    while node.get_state_16d() is None:
        time.sleep(0.1)
    logger.info("✅ Joint states received")

    logger.info("Waiting for camera images...")
    t0 = time.time()
    while node.get_images() is None:
        time.sleep(0.1)
        if time.time() - t0 > 30:
            available = {k: (v is not None) for k, v in node._images.items()}
            logger.warning(f"Camera timeout. Available: {available}")
            logger.warning("Proceeding without missing cameras (will use black placeholder)")
            break
    logger.info("✅ Camera images received (or timed out)")

    # EMA state for smoothing
    ema_action = None
    e_stop = [False]

    def signal_handler(sig, frame):
        logger.info("🛑 E-STOP! Holding position...")
        e_stop[0] = True

    signal.signal(signal.SIGINT, signal_handler)

    logger.info("=" * 60)
    logger.info(f"INFERENCE RUNNING — {'DRY RUN' if config.dry_run else 'LIVE'}")
    logger.info("Press Ctrl+C to E-stop")
    logger.info("=" * 60)

    frame_count = 0

    try:
        while frame_count < config.max_steps and not e_stop[0]:
            loop_start = time.perf_counter()

            # Get current state
            state_16d = node.get_state_16d()
            if state_16d is None:
                time.sleep(0.01)
                continue

            # Get images (use black placeholder if missing)
            images = node.get_images()
            if images is None:
                images = {}
                for cam_name in config.camera_topics:
                    with node._lock:
                        if node._images[cam_name] is not None:
                            images[cam_name] = node._images[cam_name].copy()
                        else:
                            images[cam_name] = np.zeros((480, 640, 3), dtype=np.uint8)

            # Build observation for OpenPI
            obs = {
                "state": state_16d,
                **images,  # head, wrist_right, etc.
            }

            # Run inference
            try:
                result = policy.infer(obs)
                raw_action = result["actions"]

                # Take first action from horizon
                if raw_action.ndim > 1:
                    raw_action = raw_action[0]
                raw_action = np.asarray(raw_action, dtype=np.float32)

                # EMA smoothing
                if ema_action is None:
                    ema_action = raw_action.copy()
                else:
                    ema_action = config.ema_alpha * raw_action + (1 - config.ema_alpha) * ema_action

                # Clamp max delta from current state
                delta = ema_action - state_16d
                delta = np.clip(delta, -config.max_delta_rad, config.max_delta_rad)
                clamped_action = state_16d + delta

                # Log
                if frame_count % 10 == 0:
                    right_joints = clamped_action[8:15]
                    right_delta = delta[8:15]
                    logger.info(
                        f"[{frame_count:04d}] R-arm delta: "
                        f"[{', '.join(f'{d:+.4f}' for d in right_delta)}] rad"
                    )

                # Send commands (unless dry run)
                if not config.dry_run:
                    # Right arm: indices 8-14
                    node.send_right_arm_action(clamped_action[8:15])
                    # Left arm: indices 0-6 (only if bimanual)
                    if config.arm == "both":
                        node.send_left_arm_action(clamped_action[0:7])

            except Exception as e:
                logger.warning(f"Inference error: {e}")
                import traceback
                traceback.print_exc()

            frame_count += 1

            # Maintain frequency
            elapsed = time.perf_counter() - loop_start
            sleep_time = (1.0 / config.action_frequency) - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)

    finally:
        logger.info(f"Stopped after {frame_count} frames")
        node.destroy_node()
        rclpy.shutdown()


def main():
    parser = argparse.ArgumentParser(description="Pi0.5 Real Robot Inference")
    parser.add_argument("--task", type=str, required=True,
                        help="Task description for the model")
    parser.add_argument("--arm", type=str, default="right",
                        choices=["right", "both"],
                        help="Which arm(s) to control")
    parser.add_argument("--checkpoint-dir", type=str,
                        default="./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000")
    parser.add_argument("--config", type=str, default="pi05_openarm")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print actions without sending to robot")
    parser.add_argument("--live", action="store_true",
                        help="Send actions to robot (opposite of --dry-run)")
    parser.add_argument("--fps", type=float, default=10.0)
    parser.add_argument("--max-delta", type=float, default=0.05,
                        help="Max joint change per step (rad)")
    parser.add_argument("--ema", type=float, default=0.3,
                        help="EMA smoothing factor")
    args = parser.parse_args()

    dry_run = not args.live if args.live else (args.dry_run if args.dry_run else True)

    config = RealRobotConfig(
        arm=args.arm,
        checkpoint_dir=args.checkpoint_dir,
        config_name=args.config,
        dry_run=dry_run,
        action_frequency=args.fps,
        max_delta_rad=args.max_delta,
        ema_alpha=args.ema,
    )

    # Add left wrist camera if bimanual
    if args.arm == "both":
        config.camera_topics["wrist_left"] = "/left_wrist/color/image_raw"

    run_inference(config, args.task)


if __name__ == "__main__":
    main()
