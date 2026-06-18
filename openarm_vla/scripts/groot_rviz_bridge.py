#!/usr/bin/env python3
"""
GR00T VLA → RViz Simulator Bridge.

Receives action chunks from gr00t_inference.py via UDP and publishes
them as /joint_states for RViz visualization. This replaces
joint_state_publisher_gui in the display_openarm.launch.py pipeline.

Usage:
    source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
    python3 groot_rviz_bridge.py --side right
"""

import argparse
import json
import socket
import threading
import time

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState


class GrootRvizBridge(Node):
    """Publishes GR00T-predicted joint positions to /joint_states for RViz."""

    def __init__(self, side: str):
        super().__init__("groot_rviz_bridge")
        self.side = side
        prefix = f"openarm_{side}_"
        other_side = "left" if side == "right" else "right"
        other_prefix = f"openarm_{other_side}_"

        # All joints the URDF expects (7 arm + 2 finger per arm)
        self.joint_names = [f"{prefix}joint{i}" for i in range(1, 8)]
        self.finger_names = [f"{prefix}finger_joint1", f"{prefix}finger_joint2"]
        # Other arm stays at home position
        self.other_joint_names = [f"{other_prefix}joint{i}" for i in range(1, 8)]
        self.other_finger_names = [f"{other_prefix}finger_joint1", f"{other_prefix}finger_joint2"]
        self.all_names = (self.joint_names + self.finger_names +
                          self.other_joint_names + self.other_finger_names)

        # Current positions (start at home = all zeros)
        self.positions = [0.0] * len(self.all_names)
        self._lock = threading.Lock()

        # Publisher
        self.js_pub = self.create_publisher(JointState, "/joint_states", 10)
        self.timer = self.create_timer(1.0 / 30.0, self._publish)  # 30 Hz

        # UDP receiver (from gr00t_inference.py)
        self.recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.recv_sock.bind(("127.0.0.1", 5555))
        self.recv_sock.settimeout(0.1)

        # UDP sender (joint feedback back to inference server)
        self.send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.feedback_addr = ("127.0.0.1", 5556)
        self.fb_timer = self.create_timer(0.1, self._send_feedback)  # 10 Hz

        # Action queue
        self.action_queue = []
        self.action_fps = 30.0
        self._running = True
        self._udp_thread = threading.Thread(target=self._udp_loop, daemon=True)
        self._udp_thread.start()
        self._exec_thread = threading.Thread(target=self._exec_loop, daemon=True)
        self._exec_thread.start()

        self.get_logger().info(f"GR00T RViz Bridge started (side={side})")
        self.get_logger().info(f"  Joints: {self.joint_names}")
        self.get_logger().info(f"  Listening on UDP :5555")

    def _publish(self):
        """Publish current joint positions to /joint_states."""
        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.name = self.all_names
        with self._lock:
            msg.position = list(self.positions)
        self.js_pub.publish(msg)

    def _send_feedback(self):
        """Send current joint state back to inference server."""
        with self._lock:
            joints = list(self.positions[:7])
            gripper = self.positions[7]  # finger_joint1 position
        try:
            msg = json.dumps({"joints": joints, "gripper": gripper})
            self.send_sock.sendto(msg.encode(), self.feedback_addr)
        except Exception:
            pass

    def _udp_loop(self):
        """Receive action chunks from inference server."""
        while self._running:
            try:
                data, _ = self.recv_sock.recvfrom(65536)
                chunk = json.loads(data.decode())
                if chunk.get("type") == "chunk":
                    actions = chunk.get("actions", [])
                    fps = chunk.get("fps", 30.0)
                    chunk_num = chunk.get("chunk", 0)
                    with self._lock:
                        self.action_queue = list(actions)
                        self.action_fps = fps
                    self.get_logger().info(
                        f"[Chunk {chunk_num}] Received {len(actions)} waypoints")
            except socket.timeout:
                continue
            except Exception as e:
                if self._running:
                    self.get_logger().warn(f"UDP error: {e}")

    def _exec_loop(self):
        """Execute queued actions at the correct rate."""
        while self._running:
            with self._lock:
                if not self.action_queue:
                    time.sleep(0.01)
                    continue
                action = self.action_queue.pop(0)
                fps = self.action_fps

            joints = action.get("joints", [])[:7]
            gripper = action.get("gripper", 0.0)

            # Update positions
            with self._lock:
                for i, v in enumerate(joints):
                    self.positions[i] = v
                # Map gripper 0-1 → finger prismatic joint range
                self.positions[7] = gripper * 0.04   # finger_joint1
                self.positions[8] = gripper * 0.04   # finger_joint2

            time.sleep(1.0 / fps)

    def destroy_node(self):
        self._running = False
        self.recv_sock.close()
        self.send_sock.close()
        super().destroy_node()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--side", default="right")
    args, ros_args = parser.parse_known_args()

    rclpy.init(args=ros_args)
    node = GrootRvizBridge(args.side)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
