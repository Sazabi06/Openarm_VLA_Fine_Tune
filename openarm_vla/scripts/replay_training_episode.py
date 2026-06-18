#!/usr/bin/env python3
"""
Replay recorded training episode joints in RViz.
Reads joints.csv from lerobot_data and publishes to /joint_states at 30Hz.

Usage (Terminal 3, ROS2 env):
    source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
    python3 replay_training_episode.py --episode 0

This lets you see what the CORRECT motion looks like in RViz.
Kill the joint_state_publisher_gui first: pkill -f joint_state_publisher_gui
"""

import argparse
import csv
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=0, help="Episode number (0-49)")
    parser.add_argument("--fps", type=float, default=30.0, help="Playback FPS")
    parser.add_argument("--loop", action="store_true", help="Loop the episode")
    parser.add_argument("--data-dir", default="/home/user/lerobot_data",
                        help="Path to lerobot_data directory")
    args = parser.parse_args()

    # Read joints.csv
    ep_dir = f"{args.data_dir}/episode_{args.episode:04d}"
    csv_path = f"{ep_dir}/joints.csv"
    
    print(f"Reading {csv_path}...")
    frames = []
    with open(csv_path, "r") as f:
        reader = csv.DictReader(f)
        for row in reader:
            joints = [float(row[f"pos_{i}"]) for i in range(7)]  # J1..J7
            gripper = float(row["pos_7"])
            frames.append((joints, gripper))
    
    print(f"Loaded {len(frames)} frames from episode {args.episode}")
    print(f"  First frame joints: {[f'{v:.4f}' for v in frames[0][0]]}")
    print(f"  Last  frame joints: {[f'{v:.4f}' for v in frames[-1][0]]}")
    print(f"  Duration: {len(frames)/args.fps:.1f}s at {args.fps}Hz")

    # ROS2 setup
    rclpy.init()
    node = Node("training_replay")
    pub = node.create_publisher(JointState, "/joint_states", 10)

    # Joint names for bimanual URDF (right arm active, left at zero)
    right_joints = [f"openarm_right_joint{i}" for i in range(1, 8)]
    left_joints = [f"openarm_left_joint{i}" for i in range(1, 8)]
    finger_joints = [
        "openarm_right_finger_joint1", "openarm_right_finger_joint2",
        "openarm_left_finger_joint1", "openarm_left_finger_joint2",
    ]
    all_names = right_joints + left_joints + finger_joints

    period = 1.0 / args.fps
    
    try:
        while True:
            print(f"\n▶ Playing episode {args.episode} ({len(frames)} frames)...")
            for i, (joints, gripper) in enumerate(frames):
                msg = JointState()
                msg.header.stamp = node.get_clock().now().to_msg()
                msg.name = all_names
                
                # Right arm: replay data, Left arm: zeros, Fingers: from gripper
                right_positions = joints
                left_positions = [0.0] * 7
                finger_positions = [gripper * 0.04, gripper * 0.04,  # right fingers
                                    0.0, 0.0]  # left fingers
                msg.position = right_positions + left_positions + finger_positions
                
                pub.publish(msg)
                
                if i % 30 == 0:
                    js = " ".join([f"{v:+.3f}" for v in joints])
                    print(f"  [{i:4d}/{len(frames)}] [{js}] grip={gripper:.3f}")
                
                time.sleep(period)
            
            if not args.loop:
                print("✅ Replay complete. Press Ctrl+C to exit.")
                # Hold last frame
                while True:
                    pub.publish(msg)
                    time.sleep(0.1)
            else:
                print("🔄 Looping...")
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
        print("Done.")


if __name__ == "__main__":
    main()
