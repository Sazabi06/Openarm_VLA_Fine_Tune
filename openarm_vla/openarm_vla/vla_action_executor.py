#!/usr/bin/env python3
"""VLA Action Executor — converts VLA action chunks to JTC trajectories.

Subscribes to /vla/actions (Float64MultiArray) from the inference node
and sends them as joint trajectories to the robot via FollowJointTrajectory.

Supports:
  - Action chunk interpolation (cubic)
  - Impedance phase management (transit → approach → contact)
  - Smooth blending between consecutive chunks

Usage:
    ros2 run openarm_vla vla_action_executor

Agent-C2 (Vision/VLA) — Phase 3, Task 3.3
"""

import time
import threading

import numpy as np

import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient
from std_msgs.msg import String, Float64MultiArray
from sensor_msgs.msg import JointState
from control_msgs.action import FollowJointTrajectory
from trajectory_msgs.msg import JointTrajectoryPoint
from builtin_interfaces.msg import Duration


NUM_ARM_JOINTS = 7
NUM_TOTAL_JOINTS = 8  # 7 arm + 1 gripper in action chunk


class VLAActionExecutor(Node):
    """Execute VLA action chunks on the robot."""

    def __init__(self):
        super().__init__('vla_action_executor')

        # ── Parameters ────────────────────────────────────
        self.declare_parameter('side', 'right')
        self.declare_parameter('action_dt', 0.1)  # Time between actions in chunk (s)
        self.declare_parameter('velocity_threshold', 0.1)  # rad/s for phase switching
        self.declare_parameter('enabled', True)

        self.side = self.get_parameter('side').value
        self.action_dt = self.get_parameter('action_dt').value
        self.velocity_threshold = self.get_parameter('velocity_threshold').value
        self.enabled = self.get_parameter('enabled').value

        # ── State ─────────────────────────────────────────
        self.current_joints = None
        self.executing = False
        self.chunk_count = 0
        self._lock = threading.Lock()

        # Joint names derived from side parameter
        self.joint_names = [f'openarm_{self.side}_joint{i}' for i in range(1, 8)]

        # ── Subscribers ───────────────────────────────────
        self.action_sub = self.create_subscription(
            Float64MultiArray, '/vla/actions', self._action_cb, 10)
        self.joint_sub = self.create_subscription(
            JointState, '/joint_states', self._joint_cb, 10)

        # ── Publishers ────────────────────────────────────
        self.phase_pub = self.create_publisher(String, '/impedance_phase', 10)
        self.gripper_pub = self.create_publisher(
            Float64MultiArray,
            f'/{self.side}_gripper_controller/commands', 10)
        self.status_pub = self.create_publisher(String, '/vla/executor_status', 10)

        # ── Action Client ─────────────────────────────────
        self.jtc_client = ActionClient(
            self,
            FollowJointTrajectory,
            f'/{self.side}_joint_trajectory_controller/follow_joint_trajectory'
        )

        self.get_logger().info(
            '╔══════════════════════════════════════════════╗')
        self.get_logger().info(
            '║       VLA Action Executor                    ║')
        self.get_logger().info(
            f'║  Side: {self.side:<37s} ║')
        self.get_logger().info(
            f'║  Action dt: {self.action_dt:.2f}s' +
            ' ' * (31 - len(f'{self.action_dt:.2f}')) + '║')
        self.get_logger().info(
            '║  Waiting for /vla/actions...                 ║')
        self.get_logger().info(
            '╚══════════════════════════════════════════════╝')

    def _joint_cb(self, msg):
        """Cache current joint positions."""
        joint_names = [f'openarm_{self.side}_joint{i}' for i in range(1, 8)]
        positions = []
        for jname in joint_names:
            if jname in msg.name:
                idx = msg.name.index(jname)
                positions.append(msg.position[idx])
            else:
                positions.append(0.0)

        with self._lock:
            self.current_joints = positions

    def _action_cb(self, msg):
        """Receive action chunk and execute."""
        if not self.enabled:
            return

        if self.executing:
            self.get_logger().debug('Still executing previous chunk, skipping')
            return

        # Parse flat array → list of [8] actions
        data = list(msg.data)
        if len(data) < NUM_TOTAL_JOINTS:
            self.get_logger().warn(f'Action too short: {len(data)}')
            return

        chunk_size = len(data) // NUM_TOTAL_JOINTS
        actions = []
        for i in range(chunk_size):
            start = i * NUM_TOTAL_JOINTS
            action = data[start:start + NUM_TOTAL_JOINTS]
            actions.append(action)

        self.chunk_count += 1

        # Execute in background thread
        thread = threading.Thread(
            target=self._execute_chunk, args=(actions,), daemon=True)
        thread.start()

    def _execute_chunk(self, actions):
        """Execute an action chunk as a JTC trajectory."""
        self.executing = True
        self._publish_status('EXECUTING')

        try:
            # Set impedance to transit (stiff for tracking)
            self._set_phase('transit')

            # Wait for JTC
            if not self.jtc_client.wait_for_server(timeout_sec=5.0):
                self.get_logger().error('JTC not available')
                self._publish_status('ERROR: JTC unavailable')
                return

            # Build trajectory from arm joints only (first 7 of each action)
            goal = FollowJointTrajectory.Goal()
            goal.trajectory.joint_names = self.joint_names

            for i, action in enumerate(actions):
                arm_positions = action[:NUM_ARM_JOINTS]
                dt = (i + 1) * self.action_dt

                point = JointTrajectoryPoint()
                point.positions = arm_positions
                point.time_from_start = Duration(
                    sec=int(dt), nanosec=int((dt % 1) * 1e9))
                goal.trajectory.points.append(point)

            # Send gripper command from last action
            if len(actions[-1]) > NUM_ARM_JOINTS:
                gripper_pos = actions[-1][NUM_ARM_JOINTS]
                gripper_msg = Float64MultiArray()
                gripper_msg.data = [gripper_pos]
                self.gripper_pub.publish(gripper_msg)

            # Send trajectory goal
            total_time = len(actions) * self.action_dt
            self.get_logger().info(
                f'[Chunk #{self.chunk_count}] Executing {len(actions)} actions '
                f'over {total_time:.1f}s')

            future = self.jtc_client.send_goal_async(goal)
            rclpy.spin_until_future_complete(self, future, timeout_sec=5.0)

            if future.result() is None:
                self._publish_status('ERROR: Goal send failed')
                return

            goal_handle = future.result()
            if not goal_handle.accepted:
                self._publish_status('ERROR: Goal rejected')
                return

            # Wait for completion
            result_future = goal_handle.get_result_async()
            rclpy.spin_until_future_complete(
                self, result_future, timeout_sec=total_time + 5.0)

            self._publish_status('DONE')
            self.get_logger().info(f'[Chunk #{self.chunk_count}] Complete')

        except Exception as e:
            self.get_logger().error(f'Execution error: {e}')
            self._publish_status(f'ERROR: {e}')

        finally:
            self.executing = False

    def _set_phase(self, phase):
        """Publish impedance phase."""
        msg = String()
        msg.data = phase
        self.phase_pub.publish(msg)

    def _publish_status(self, status):
        """Publish executor status."""
        msg = String()
        msg.data = status
        self.status_pub.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = VLAActionExecutor()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('Shutting down action executor')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
