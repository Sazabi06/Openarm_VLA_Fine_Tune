#!/usr/bin/env python3
"""
VLA Bridge Node — receives joint commands from the VLA server via UDP
and sends them to the robot's Joint Trajectory Controller.

Runs in the system Python (ROS2 Humble, Python 3.10).
No lerobot/torch dependency needed.

Usage:
    ros2 run openarm_vla vla_bridge_node --ros-args -p dry_run:=true

Architecture:
    [VLA Server] → [UDP:5555] → [This Node] → [JTC] → [Robot]
                  ← [UDP:5556] ← [joint feedback]
"""

import json
import socket
import threading
import time

import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
from control_msgs.action import GripperCommand
from builtin_interfaces.msg import Duration


class VLABridgeNode(Node):
    """Bridge between the VLA inference server (conda) and ROS2."""

    def __init__(self):
        super().__init__('vla_bridge_node')

        # ── Parameters ────────────────────────────────────
        self.declare_parameter('dry_run', True)
        self.declare_parameter('side', 'right')
        self.declare_parameter('action_dt', 0.1)   # seconds per action step
        self.declare_parameter('slow_mode', False)  # Slow/gentle movements
        self.declare_parameter('udp_port', 5555)     # receive from VLA server
        self.declare_parameter('feedback_port', 5556) # send joint state back

        self.dry_run = self.get_parameter('dry_run').value
        self.side = self.get_parameter('side').value
        self.action_dt = self.get_parameter('action_dt').value
        self.slow_mode = self.get_parameter('slow_mode').value
        self.udp_port = self.get_parameter('udp_port').value
        self.feedback_port = self.get_parameter('feedback_port').value

        # ── State ─────────────────────────────────────────
        self.current_joints = None
        self.current_gripper = 0.0
        self.joint_names = [f'openarm_{self.side}_joint{i}' for i in range(1, 8)]
        self.action_count = 0
        self._lock = threading.Lock()

        # ── ROS2 Subscribers ──────────────────────────────
        self.joint_sub = self.create_subscription(
            JointState, '/joint_states', self._joint_cb, 10)

        # ── ROS2 Publishers / Action Clients ──────────────
        self.jtc_pub = self.create_publisher(
            JointTrajectory,
            f'/{self.side}_joint_trajectory_controller/joint_trajectory', 10)
        self.gripper_client = ActionClient(
            self, GripperCommand,
            f'/{self.side}_gripper_controller/gripper_cmd')
        self.status_pub = self.create_publisher(
            String, '/vla/bridge_status', 10)

        # ── UDP Sockets ───────────────────────────────────
        self.recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.recv_sock.bind(("127.0.0.1", self.udp_port))
        self.recv_sock.settimeout(0.1)  # 100ms timeout for clean shutdown

        self.send_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.feedback_addr = ("127.0.0.1", self.feedback_port)

        # ── UDP Receiver Thread ───────────────────────────
        self._running = True
        self._udp_thread = threading.Thread(target=self._udp_loop, daemon=True)
        self._udp_thread.start()

        # ── Joint Feedback Timer (send joint state to VLA server at 10Hz) ──
        self.feedback_timer = self.create_timer(0.1, self._send_joint_feedback)

        # ── Startup Banner ────────────────────────────────
        mode = "DRY RUN (printing only)" if self.dry_run else "LIVE (sending to robot)"
        if self.slow_mode:
            mode += " [SLOW/GENTLE]"
        self.get_logger().info('╔══════════════════════════════════════════════╗')
        self.get_logger().info('║       VLA Bridge Node                        ║')
        self.get_logger().info(f'║  Mode: {mode:<37s} ║')
        self.get_logger().info(f'║  Side: {self.side:<37s} ║')
        self.get_logger().info(f'║  UDP:  localhost:{self.udp_port:<27d} ║')
        self.get_logger().info('╚══════════════════════════════════════════════╝')

    def _joint_cb(self, msg):
        """Cache current joint positions from robot."""
        positions = []
        for jname in self.joint_names[:7]:  # All 7 joints for GR00T state
            if jname in msg.name:
                idx = msg.name.index(jname)
                positions.append(msg.position[idx])
            else:
                positions.append(0.0)

        # Also get gripper (finger) position
        gripper_name = f'openarm_{self.side}_finger_joint1'
        gripper_pos = 0.0
        if gripper_name in msg.name:
            idx = msg.name.index(gripper_name)
            gripper_pos = msg.position[idx]

        with self._lock:
            self.current_joints = positions
            self.current_gripper = gripper_pos

    def _send_joint_feedback(self):
        """Send current joint state back to VLA server via UDP."""
        with self._lock:
            joints = self.current_joints
            gripper = self.current_gripper

        if joints is None:
            return

        try:
            msg = json.dumps({"joints": joints, "gripper": gripper})
            self.send_sock.sendto(msg.encode(), self.feedback_addr)
        except Exception:
            pass  # Non-critical

    def _udp_loop(self):
        """Background thread: receive actions from VLA server via UDP."""
        while self._running:
            try:
                data, _ = self.recv_sock.recvfrom(65536)  # Larger buffer for chunks
                action_data = json.loads(data.decode())
                msg_type = action_data.get("type", "single")

                if msg_type == "chunk":
                    self._process_chunk(action_data)
                else:
                    self._process_action(action_data)
            except socket.timeout:
                continue
            except json.JSONDecodeError as e:
                self.get_logger().warn(f"Bad UDP data: {e}")
            except Exception as e:
                if self._running:
                    self.get_logger().error(f"UDP error: {e}")

    def _process_chunk(self, chunk_data):
        """Process a chunk of actions — build multi-point trajectory.

        Subsamples to every 6th waypoint (matching the proven replay script)
        for smoother JTC interpolation. 50 pts at 30fps → ~9 pts at 5fps.
        """
        actions = chunk_data.get("actions", [])
        fps = chunk_data.get("fps", 30.0)
        step = chunk_data.get("step", 0)
        chunk_num = chunk_data.get("chunk", 0)

        if not actions:
            self.get_logger().warn("Empty chunk received")
            return

        self.action_count += len(actions)

        if self.dry_run:
            joints_str = " ".join([f"{v:+.4f}" for v in actions[0]["joints"][:6]])
            self.get_logger().info(
                f"[DRY RUN] Chunk {chunk_num} | {len(actions)} waypoints | "
                f"First: [{joints_str}]")
            return

        # ── Subsample: every 6th frame + always the last ──
        subsample_step = 2  # GR00T uses 16-step chunks (SmolVLA used 6 for 50-step)
        indices = list(range(0, len(actions), subsample_step))
        if indices[-1] != len(actions) - 1:
            indices.append(len(actions) - 1)

        # ── Build multi-point trajectory ──
        traj = JointTrajectory()
        traj.joint_names = self.joint_names  # 7 joints

        dt_step = 1.0 / fps  # Original frame timing
        last_gripper = 0.0

        for idx in indices:
            action = actions[idx]
            point = JointTrajectoryPoint()
            positions = list(action["joints"][:7])
            while len(positions) < 7:
                positions.append(0.0)
            point.positions = positions

            # Time from start based on original frame index
            t = (idx + 1) * dt_step
            point.time_from_start = Duration(
                sec=int(t), nanosec=int((t % 1) * 1e9))
            traj.points.append(point)
            last_gripper = action.get("gripper", 0.0)

        self.jtc_pub.publish(traj)

        # Send gripper command via action (same as proven replay script)
        self._send_gripper(last_gripper)

        total_time = len(actions) * dt_step
        js0 = " ".join([f"{v:+.4f}" for v in actions[0]["joints"][:6]])
        jsN = " ".join([f"{v:+.4f}" for v in actions[-1]["joints"][:6]])
        self.get_logger().info(
            f"[LIVE] Chunk {chunk_num} | {len(indices)} of {len(actions)} pts "
            f"over {total_time:.2f}s | Grip: {last_gripper:+.3f}")
        self.get_logger().info(f"  Start: [{js0}]")
        self.get_logger().info(f"  End:   [{jsN}]")

        # Publish status
        status_msg = String()
        status_msg.data = f"{'DRY_RUN' if self.dry_run else 'LIVE'}: chunk={chunk_num} pts={len(actions)}"
        self.status_pub.publish(status_msg)

    def _process_action(self, action_data):
        """Process a single action (legacy mode)."""
        joints = action_data.get("joints", [])
        gripper = action_data.get("gripper", 0.0)
        step = action_data.get("step", 0)
        hz = action_data.get("hz", 0.0)

        if len(joints) < 6:
            self.get_logger().warn(f"Received only {len(joints)} joints, need 6")
            return

        self.action_count += 1

        if self.dry_run:
            joints_str = " ".join([f"{v:+.4f}" for v in joints[:6]])
            if self.action_count % 5 == 0:
                self.get_logger().info(
                    f"[DRY RUN] Step {step} | {hz:.1f}Hz | "
                    f"Joints: [{joints_str}] | Gripper: {gripper:+.4f}")
        else:
            self._send_single_point(joints, gripper)

            if self.action_count % 5 == 0:
                joints_str = " ".join([f"{v:+.4f}" for v in joints[:6]])
                self.get_logger().info(
                    f"[LIVE] Step {step} | Joints: [{joints_str}] | Grip: {gripper:+.3f}")

        # Publish status
        status_msg = String()
        status_msg.data = f"{'DRY_RUN' if self.dry_run else 'LIVE'}: step={step} hz={hz:.1f}"
        self.status_pub.publish(status_msg)

    def _send_single_point(self, joints, gripper):
        """Send a single-point trajectory (legacy/replay mode)."""
        traj = JointTrajectory()
        traj.joint_names = self.joint_names

        point = JointTrajectoryPoint()
        positions = list(joints[:7])
        while len(positions) < 7:
            positions.append(0.0)
        point.positions = positions
        dt = 2.0 if self.slow_mode else self.action_dt
        point.time_from_start = Duration(
            sec=int(dt), nanosec=int((dt % 1) * 1e9))
        traj.points.append(point)

        self.jtc_pub.publish(traj)

        self._send_gripper(gripper)

    def _send_gripper(self, position):
        """Send gripper command via GripperCommand action."""
        if not self.gripper_client.server_is_ready():
            return
        goal = GripperCommand.Goal()
        goal.command.position = position
        goal.command.max_effort = 10.0
        self.gripper_client.send_goal_async(goal)

    def destroy_node(self):
        """Clean shutdown."""
        self._running = False
        self.recv_sock.close()
        self.send_sock.close()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = VLABridgeNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('Shutting down VLA bridge node')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
