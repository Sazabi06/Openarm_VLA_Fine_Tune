#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
System Test Script

Functionality:
- Verify package structure
- Check dependencies
- Test basic functionality
"""

import os
import sys
import subprocess

# Color Definitions
RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
NC = '\033[0m'

def print_header(text):
    print("\n" + "="*50)
    print(text)
    print("="*50)

def print_success(text):
    print(f"{GREEN}✓ {text}{NC}")

def print_warning(text):
    print(f"{YELLOW}⚠ {text}{NC}")

def print_error(text):
    print(f"{RED}✗ {text}{NC}")

def check_python_package(package):
    """Check if Python package is installed"""
    try:
        __import__(package)
        return True
    except ImportError:
        return False

def check_command(cmd):
    """Check if command is available"""

    try:
        subprocess.run(cmd, shell=True, check=True, 
                      capture_output=True, timeout=5)
        return True
    except:
        return False

def main():
    print_header("Bimanual Arm Control System Test")
    
    errors = []
    warnings = []
    
    # 1. Check Python Version
    print("\n[1/8] Checking Python Version...")
    version = sys.version_info
    if version.major == 3 and version.minor >= 10:
        print_success(f"Python {version.major}.{version.minor}.{version.micro}")
    else:
        print_warning(f"Python {version.major}.{version.minor}.{version.micro} (Recommended 3.10+)")
        warnings.append("Python Version")
    
    # 2. Check ROS2
    print("\n[2/8] Checking ROS2 Environment...")
    ros_distro = os.environ.get('ROS_DISTRO', '')
    if ros_distro:
        print_success(f"ROS2 {ros_distro}")
    else:
        print_error("ROS2 environment not detected")
        errors.append("ROS2 Environment")
    
    # 3. Check Python Dependencies
    print("\n[3/8] Checking Python Dependencies...")
    required_packages = ['rclpy', 'numpy', 'tkinter']
    for pkg in required_packages:
        if check_python_package(pkg):
            print_success(f"{pkg}")
        else:
            print_error(f"{pkg} not installed")
            errors.append(f"Python Package: {pkg}")
    
    # 4. Check ROS2 Packages
    print("\n[4/8] Checking ROS2 Packages...")
    ros_packages = ['rviz2', 'robot_state_publisher', 'joint_state_publisher']
    for pkg in ros_packages:
        if check_command(f'ros2 pkg list | grep {pkg}'):
            print_success(f"{pkg}")
        else:
            print_warning(f"{pkg} not installed")
            warnings.append(f"ROS2 Package: {pkg}")
    
    # 5. Check CAN Tools
    print("\n[5/8] Checking CAN Tools...")
    if check_command('which cansend'):
        print_success("can-utils installed")
    else:
        print_warning("can-utils not installed (Required for real mode)")
        warnings.append("can-utils")
    
    # 6. Check CAN Interfaces
    print("\n[6/8] Checking CAN Interfaces...")
    if os.path.exists('/sys/class/net/can0'):
        print_success("can0 interface exists")
    else:
        print_warning("can0 interface missing (Required for real mode)")
        warnings.append("can0 interface")
    
    if os.path.exists('/sys/class/net/can1'):
        print_success("can1 interface exists")
    else:
        print_warning("can1 interface missing (Required for real mode)")
        warnings.append("can1 interface")
    
    # 7. Check Package Structure
    print("\n[7/8] Checking Package Structure...")
    required_files = [
        'package.xml',
        'setup.py',
        'bimanual_control/__init__.py',
        'bimanual_control/bimanual_arm_controller.py',
        'bimanual_control/arm_control_gui.py',
        'launch/bimanual_control.launch.py',
    ]
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    for file in required_files:
        file_path = os.path.join(script_dir, file)
        if os.path.exists(file_path):
            print_success(f"{file}")
        else:
            print_error(f"{file} missing")
            errors.append(f"File: {file}")
    
    # 8. Check Permissions
    print("\n[8/8] Checking Script Permissions...")
    executable_scripts = ['install.sh', 'setup_can.sh']
    for script in executable_scripts:
        script_path = os.path.join(script_dir, script)
        if os.path.exists(script_path):
            if os.access(script_path, os.X_OK):
                print_success(f"{script} executable")
            else:
                print_warning(f"{script} not executable")
                warnings.append(f"Permission: {script}")
    
    # Summary
    print_header("Test Results")
    
    if errors:
        print(f"\n{RED}Errors ({len(errors)}):{NC}")
        for e in errors:
            print(f"  - {e}")
    
    if warnings:
        print(f"\n{YELLOW}Warnings ({len(warnings)}):{NC}")
        for w in warnings:
            print(f"  - {w}")
    
    if not errors and not warnings:
        print(f"\n{GREEN}✓ All checks passed!{NC}")
        print("\nYou can start using the system:")
        print("  ros2 launch bimanual_control bimanual_control.launch.py mode:=simulation")
        return 0
    elif not errors:
        print(f"\n{YELLOW}⚠ System usable, but with warnings{NC}")
        print("\nYou can start using the system (Simulation mode):")
        print("  ros2 launch bimanual_control bimanual_control.launch.py mode:=simulation")
        return 0
    else:
        print(f"\n{RED}✗ Please fix errors before using system{NC}")
        return 1

if __name__ == '__main__':
    sys.exit(main())
