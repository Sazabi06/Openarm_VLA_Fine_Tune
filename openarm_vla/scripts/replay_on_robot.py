#!/usr/bin/env python3
"""
Replay a recorded training episode on the REAL robot via the joint trajectory controller.

Reads joints.csv from lerobot_data and sends multi-point trajectories
to /right_joint_trajectory_controller/joint_trajectory.

Usage:
    # Terminal 1: ros2 launch openarm_bringup openarm.bimanual.launch.py
    # Terminal 2: ros2 launch openarm_compliance_controller compliance.launch.py
    # Terminal 3:
    source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
    python3 replay_on_robot.py --episode 0
"""

import argparse
import csv
import time

import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from builtin_interfaces.msg import Duration
from control_msgs.action import GripperCommand


class ReplayNode(Node):
    def __init__(self, side='right'):
        super().__init__('replay_on_robot')
        self.side = side
        self.joint_names = [f'openarm_{side}_joint{i}' for i in range(1, 8)]

        self.jtc_pub = self.create_publisher(
            JointTrajectory,
            f'/{side}_joint_trajectory_controller/joint_trajectory', 10)

        self.gripper_client = ActionClient(
            self, GripperCommand,
            f'/{side}_gripper_controller/gripper_cmd')

        self.get_logger().info(f"Replay node ready (side={side})")

    def send_chunk(self, frames, fps, chunk_idx, total_chunks):
        """Send a chunk of frames as a multi-point trajectory."""
        traj = JointTrajectory()
        traj.joint_names = self.joint_names

        # Subsample: every 6th frame for smoother JTC interpolation
        subsample = 6
        indices = list(range(0, len(frames), subsample))
        if indices[-1] != len(frames) - 1:
            indices.append(len(frames) - 1)

        dt = 1.0 / fps
        last_grip = 0.0

        for idx in indices:
            joints, grip = frames[idx]
            point = JointTrajectoryPoint()
            point.positions = list(joints)
            t = (idx + 1) * dt
            point.time_from_start = Duration(
                sec=int(t), nanosec=int((t % 1) * 1e9))
            traj.points.append(point)
            last_grip = grip

        self.jtc_pub.publish(traj)

        # Send gripper
        if self.gripper_client.server_is_ready():
            goal = GripperCommand.Goal()
            goal.command.position = float(last_grip) * 0.04
            goal.command.max_effort = 5.0
            self.gripper_client.send_goal_async(goal)

        js0 = " ".join([f"{v:+.4f}" for v in frames[0][0]])
        jsN = " ".join([f"{v:+.4f}" for v in frames[-1][0]])
        self.get_logger().info(
            f"[{chunk_idx+1}/{total_chunks}] Sent {len(indices)} of {len(frames)} pts, "
            f"grip={last_grip:.3f}")
        self.get_logger().info(f"  Start: [{js0}]")
        self.get_logger().info(f"  End:   [{jsN}]")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=0)
    parser.add_argument("--fps", type=float, default=30.0)
    parser.add_argument("--chunk-size", type=int, default=60,
                        help="Frames per trajectory chunk (default: 60 = 2s at 30fps)")
    parser.add_argument("--side", default="right")
    parser.add_argument("--data-dir", default="/home/user/lerobot_data")
    args = parser.parse_args()

    # Read training data
    ep_dir = f"{args.data_dir}/episode_{args.episode:04d}"
    csv_path = f"{ep_dir}/joints.csv"

    print(f"Reading {csv_path}...")
    frames = []
    with open(csv_path) as f:
        for row in csv.DictReader(f):
            joints = [float(row[f"pos_{i}"]) for i in range(7)]
            grip = float(row["pos_7"])
            frames.append((joints, grip))

    print(f"Loaded {len(frames)} frames ({len(frames)/args.fps:.1f}s at {args.fps}Hz)")
    print(f"  Start: [{' '.join(f'{v:+.4f}' for v in frames[0][0])}]")
    print(f"  End:   [{' '.join(f'{v:+.4f}' for v in frames[-1][0])}]")

    # ROS2
    rclpy.init()
    node = ReplayNode(args.side)

    # Wait for gripper action server
    print("Waiting for gripper action server...")
    node.gripper_client.wait_for_server(timeout_sec=5.0)
    print("Ready. Starting replay in 3s...")
    time.sleep(3)

    # Send chunks
    chunk_size = args.chunk_size
    n_chunks = (len(frames) + chunk_size - 1) // chunk_size

    try:
        for i in range(n_chunks):
            start = i * chunk_size
            end = min(start + chunk_size, len(frames))
            chunk = frames[start:end]

            node.send_chunk(chunk, args.fps, i, n_chunks)

            # Wait for chunk to execute
            wait_time = len(chunk) / args.fps
            time.sleep(wait_time)

        print("\n✅ Replay complete!")
        print("Robot should now be at the final recorded position.")
        print("Press Ctrl+C to exit.")

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
        print("Done.")


if __name__ == "__main__":
    main()
