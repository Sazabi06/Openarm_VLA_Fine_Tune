#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bimanual Arm Control System Launch File
Bimanual Arm Control Launch File

Usage:
1. Simulation mode (RViz + joint_state_publisher_gui):
   ros2 launch bimanual_control bimanual_control.launch.py mode:=simulation

2. Real robot arm mode (ros2_control + hardware):
   ros2 launch bimanual_control bimanual_control.launch.py mode:=real

References:
  - https://docs.openarm.dev/software/description/
  - https://github.com/enactic/openarm_ros2
"""

import os
import subprocess

from launch import LaunchDescription, LaunchContext
from launch.actions import (
    DeclareLaunchArgument,
    OpaqueFunction,
    TimerAction,
)
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory


# ---------------------------------------------------------------------------
# Helper: generate bimanual robot_description via xacro
# ---------------------------------------------------------------------------
def _generate_robot_description(use_fake_hardware: bool = False) -> str:
    """Load the OpenArm bimanual URDF using the official xacro entry-point."""
    try:
        desc_pkg = get_package_share_directory('openarm_description')
        xacro_file = os.path.join(desc_pkg, 'urdf', 'robot', 'v10.urdf.xacro')
        if not os.path.exists(xacro_file):
            xacro_file = os.path.expanduser(
                '~/ros2_ws/src/openarm_description/urdf/robot/v10.urdf.xacro')

        cmd = [
            'xacro', xacro_file,
            'arm_type:=v10',
            'bimanual:=true',
        ]
        if use_fake_hardware:
            cmd += ['ros2_control:=true', 'use_fake_hardware:=true']

        return subprocess.check_output(cmd, text=True)
    except Exception as e:
        print(f'[WARN] Failed to load OpenArm URDF: {e}')
        return ('<?xml version="1.0"?>'
                '<robot name="openarm_bimanual"><link name="world"/></robot>')


# ---------------------------------------------------------------------------
# OpaqueFunction: choose nodes based on mode
# ---------------------------------------------------------------------------
def _launch_setup(context: LaunchContext):
    mode_str = context.perform_substitution(LaunchConfiguration('mode'))
    start_rviz = LaunchConfiguration('start_rviz')

    nodes = []

    # -- Shared: RViz config ------------------------------------------------
    pkg_share = get_package_share_directory('bimanual_control')
    rviz_cfg = os.path.join(pkg_share, 'rviz', 'bimanual_control.rviz')

    rviz_node = Node(
        package='rviz2',
        executable='rviz2',
        name='rviz2',
        output='screen',
        arguments=['-d', rviz_cfg] if os.path.exists(rviz_cfg) else [],
        condition=IfCondition(start_rviz),
    )

    if mode_str == 'simulation':
        # ==================================================================
        # SIMULATION: pure visualisation – no controller, no conflict
        #   robot_state_publisher  (publishes TF from URDF)
        #   joint_state_publisher_gui  (sole publisher of /joint_states)
        #   rviz2
        # ==================================================================
        robot_desc = _generate_robot_description(use_fake_hardware=False)

        robot_state_pub = Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            name='robot_state_publisher',
            output='screen',
            parameters=[{
                'robot_description': robot_desc,
                'publish_frequency': 50.0,
            }],
        )

        joint_state_gui = Node(
            package='joint_state_publisher_gui',
            executable='joint_state_publisher_gui',
            name='joint_state_publisher_gui',
            output='screen',
        )

        nodes += [robot_state_pub, joint_state_gui, rviz_node]

    else:
        # ==================================================================
        # REAL / FAKE-HW: ros2_control stack (mirrors openarm_bringup)
        #   robot_state_publisher
        #   ros2_control_node  (controller_manager)
        #   joint_state_broadcaster  (sole publisher of /joint_states)
        #   bimanual_arm_controller  (our custom node – sends commands)
        #   arm_control_gui          (optional)
        #   rviz2
        # ==================================================================
        robot_desc = _generate_robot_description(use_fake_hardware=True)
        robot_desc_param = {'robot_description': robot_desc}

        robot_state_pub = Node(
            package='robot_state_publisher',
            executable='robot_state_publisher',
            name='robot_state_publisher',
            output='screen',
            parameters=[robot_desc_param],
        )

        # Controller manager (ros2_control_node)
        try:
            bringup_pkg = get_package_share_directory('openarm_bringup')
            controllers_yaml = os.path.join(
                bringup_pkg, 'config', 'v10_controllers',
                'openarm_v10_bimanual_controllers.yaml')
        except Exception:
            controllers_yaml = ''

        control_node = Node(
            package='controller_manager',
            executable='ros2_control_node',
            output='both',
            parameters=([robot_desc_param, controllers_yaml]
                        if controllers_yaml
                        else [robot_desc_param]),
        )

        # Spawners (delayed so controller_manager is ready)
        jsb_spawner = Node(
            package='controller_manager',
            executable='spawner',
            arguments=['joint_state_broadcaster',
                       '--controller-manager', '/controller_manager'],
        )

        left_ctrl_spawner = Node(
            package='controller_manager',
            executable='spawner',
            arguments=['left_joint_trajectory_controller',
                       '-c', '/controller_manager'],
        )

        right_ctrl_spawner = Node(
            package='controller_manager',
            executable='spawner',
            arguments=['right_joint_trajectory_controller',
                       '-c', '/controller_manager'],
        )

        # Our custom bimanual controller node
        bimanual_controller = Node(
            package='bimanual_control',
            executable='bimanual_arm_controller',
            name='bimanual_arm_controller',
            output='screen',
            parameters=[{
                'mode': LaunchConfiguration('mode'),
                'left_arm_namespace':
                    LaunchConfiguration('left_arm_namespace'),
                'right_arm_namespace':
                    LaunchConfiguration('right_arm_namespace'),
                'trajectory_duration':
                    LaunchConfiguration('trajectory_duration'),
                'safety_confirmation':
                    LaunchConfiguration('safety_confirmation'),
                'velocity_scaling':
                    LaunchConfiguration('velocity_scaling'),
            }],
        )

        # GUI (optional)
        gui_node = Node(
            package='bimanual_control',
            executable='arm_control_gui',
            name='arm_control_gui',
            output='screen',
            condition=IfCondition(LaunchConfiguration('start_gui')),
        )

        nodes += [robot_state_pub, control_node]
        nodes.append(TimerAction(period=1.0, actions=[jsb_spawner]))
        nodes.append(TimerAction(period=2.0,
                                 actions=[left_ctrl_spawner,
                                          right_ctrl_spawner]))
        nodes.append(TimerAction(period=3.0, actions=[bimanual_controller]))
        nodes.append(TimerAction(period=4.0, actions=[gui_node]))
        nodes.append(rviz_node)

    return nodes


# ---------------------------------------------------------------------------
# generate_launch_description
# ---------------------------------------------------------------------------
def generate_launch_description():
    return LaunchDescription([
        # -- Launch arguments -----------------------------------------------
        DeclareLaunchArgument(
            'mode', default_value='simulation',
            description='Operation mode: "simulation" or "real"'),
        DeclareLaunchArgument(
            'start_gui', default_value='true',
            description='Whether to start the GUI'),
        DeclareLaunchArgument(
            'start_rviz', default_value='true',
            description='Whether to start RViz'),
        DeclareLaunchArgument(
            'trajectory_duration', default_value='3.0',
            description='Trajectory execution duration (s)'),
        DeclareLaunchArgument(
            'velocity_scaling', default_value='0.5',
            description='Velocity scaling factor (0.0-1.0)'),
        DeclareLaunchArgument(
            'safety_confirmation', default_value='true',
            description='Require confirmation before real execution'),
        DeclareLaunchArgument(
            'left_can_interface', default_value='can0',
            description='CAN interface for left arm'),
        DeclareLaunchArgument(
            'right_can_interface', default_value='can1',
            description='CAN interface for right arm'),
        DeclareLaunchArgument(
            'left_arm_namespace', default_value='left_arm',
            description='Namespace for left arm'),
        DeclareLaunchArgument(
            'right_arm_namespace', default_value='right_arm',
            description='Namespace for right arm'),
        # -- Nodes (resolved at launch time based on mode) ------------------
        OpaqueFunction(function=_launch_setup),
    ])