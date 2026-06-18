"""
RViz display launch WITHOUT joint_state_publisher_gui.
Use this for VLA inference testing to avoid publisher conflicts.

Usage:
    ros2 launch openarm_vla display_vla.launch.py arm_type:=v10 bimanual:=true
"""

import os
import xacro

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription, LaunchContext
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration

from launch_ros.actions import Node


def robot_state_publisher_spawner(context: LaunchContext, arm_type, ee_type, bimanual):
    arm_type_str = context.perform_substitution(arm_type)
    ee_type_str = context.perform_substitution(ee_type)
    bimanual_str = context.perform_substitution(bimanual)

    xacro_path = os.path.join(
        get_package_share_directory("openarm_description"),
        "urdf", "robot", f"{arm_type_str}.urdf.xacro"
    )

    robot_description = xacro.process_file(
        xacro_path,
        mappings={
            "arm_type": arm_type_str,
            "ee_type": ee_type_str,
            "bimanual": bimanual_str,
        }
    ).toprettyxml(indent="  ")

    return [
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            name="robot_state_publisher",
            output="screen",
            parameters=[{"robot_description": robot_description}],
        )
    ]


def rviz_spawner(context: LaunchContext, bimanual):
    bimanual_str = context.perform_substitution(bimanual)

    rviz_config_file = "bimanual.rviz" if bimanual_str.lower() == "true" else "arm_only.rviz"
    rviz_config_path = os.path.join(
        get_package_share_directory("openarm_description"),
        "rviz", rviz_config_file
    )

    return [
        Node(
            package="rviz2",
            executable="rviz2",
            name="rviz2",
            arguments=["--display-config", rviz_config_path],
            output="screen"
        ),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("arm_type", description="Arm type (e.g., v10)"),
        DeclareLaunchArgument("ee_type", default_value="openarm_hand"),
        DeclareLaunchArgument("bimanual", default_value="false"),

        OpaqueFunction(
            function=robot_state_publisher_spawner,
            args=[
                LaunchConfiguration("arm_type"),
                LaunchConfiguration("ee_type"),
                LaunchConfiguration("bimanual"),
            ]
        ),

        # NO joint_state_publisher_gui — bridge will control joints
        OpaqueFunction(
            function=rviz_spawner,
            args=[LaunchConfiguration("bimanual")]
        ),
    ])
