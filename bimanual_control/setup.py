#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Bimanual Arm Control Package - Setup Configuration
Bimanual Arm Control Package - Setup Configuration
"""

from setuptools import setup
import os
from glob import glob

package_name = 'bimanual_control'

setup(
    name=package_name,
    version='1.0.0',
    packages=[package_name],
    data_files=[
        # Install resource files
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        # Install package.xml
        ('share/' + package_name, ['package.xml']),
        # Install launch files
        (os.path.join('share', package_name, 'launch'), 
            glob('launch/*.py')),
        # Install RViz configuration
        (os.path.join('share', package_name, 'rviz'), 
            glob('rviz/*.rviz')),
        # Install config files
        (os.path.join('share', package_name, 'config'), 
            glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='ROS2 Control Expert',
    maintainer_email='ros2@example.com',
    description='Bimanual Arm Position Control System with Safe GUI',
    license='Apache License 2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            # Main control node
            'bimanual_arm_controller = bimanual_control.bimanual_arm_controller:main',
            # GUI node
            'arm_control_gui = bimanual_control.arm_control_gui:main',
            # Capture and execute node
            'capture_and_execute = bimanual_control.capture_and_execute:main',
            # Test node
            'test_controller = bimanual_control.test_controller:main',
        ],
    },
)
