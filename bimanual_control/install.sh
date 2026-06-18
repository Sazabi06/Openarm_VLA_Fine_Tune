#!/bin/bash
# Bimanual Arm Control System Installation Script

set -e

echo "=============================================="
echo "Bimanual Arm Control System Installation"
echo "=============================================="

# Color Definitions
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check ROS2 Environment
echo ""
echo "[1/6] Checking ROS2 Environment..."
if [ -z "$ROS_DISTRO" ]; then
    echo -e "${RED}Error: ROS2 environment not detected${NC}"
    echo "Please source ROS2 first: source /opt/ros/humble/setup.bash"
    exit 1
fi
echo -e "${GREEN}✓ ROS2 $ROS_DISTRO detected${NC}"

# Create Workspace
echo ""
echo "[2/6] Creating Workspace..."
WORKSPACE="$HOME/ros2_ws"
if [ ! -d "$WORKSPACE" ]; then
    mkdir -p "$WORKSPACE/src"
    echo -e "${GREEN}✓ Workspace created: $WORKSPACE${NC}"
else
    echo -e "${YELLOW}⚠ Workspace already exists: $WORKSPACE${NC}"
fi

# Copy package to workspace
echo ""
echo "[3/6] Copying package to workspace..."
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PACKAGE_NAME="bimanual_control"

if [ -d "$WORKSPACE/src/$PACKAGE_NAME" ]; then
    echo -e "${YELLOW}⚠ Package already exists, updating...${NC}"
    rm -rf "$WORKSPACE/src/$PACKAGE_NAME"
fi

cp -r "$SCRIPT_DIR" "$WORKSPACE/src/$PACKAGE_NAME"
echo -e "${GREEN}✓ Package copied to: $WORKSPACE/src/$PACKAGE_NAME${NC}"

# Install Dependencies
echo ""
echo "[4/6] Installing Dependencies..."
cd "$WORKSPACE"

# Check rosdep
if ! command -v rosdep &> /dev/null; then
    echo -e "${YELLOW}⚠ rosdep not installed, installing...${NC}"
    sudo apt-get update
    sudo apt-get install -y python3-rosdep
    sudo rosdep init || true
    rosdep update
fi

# Install package dependencies
rosdep install --from-paths src --ignore-src -r -y || true
echo -e "${GREEN}✓ Dependencies installed${NC}"

# Check and install tkinter
if ! python3 -c "import tkinter" 2>/dev/null; then
    echo -e "${YELLOW}⚠ tkinter not installed, installing...${NC}"
    sudo apt-get install -y python3-tk
fi

# Build
echo ""
echo "[5/6] Building Package..."
cd "$WORKSPACE"
colcon build --packages-select $PACKAGE_NAME --symlink-install
echo -e "${GREEN}✓ Build complete${NC}"

# Setup Environment
echo ""
echo "[6/6] Setting up Environment..."
if ! grep -q "source $WORKSPACE/install/setup.bash" ~/.bashrc; then
    echo "source $WORKSPACE/install/setup.bash" >> ~/.bashrc
    echo -e "${GREEN}✓ Added to .bashrc${NC}"
fi

# Add udev rules (if CAN device permission needed)
if [ ! -f "/etc/udev/rules.d/99-can.rules" ]; then
    echo -e "${YELLOW}⚠ Recommend adding CAN device udev rules for permissions${NC}"
    echo "   Run: sudo ./setup_can.sh"
fi

echo ""
echo "=============================================="
echo -e "${GREEN}Installation Complete!${NC}"
echo "=============================================="
echo ""
echo "Usage:"
echo "  1. Re-source environment:"
echo "     source ~/.bashrc"
echo ""
echo "  2. Start Simulation Mode:"
echo "     ros2 launch bimanual_control bimanual_control.launch.py mode:=simulation"
echo ""
echo "  3. Start Real Robot Mode:"
echo "     ros2 launch bimanual_control bimanual_control.launch.py mode:=real"
echo ""
echo "  4. Start GUI only:"
echo "     ros2 run bimanual_control arm_control_gui"
echo ""
echo "=============================================="
