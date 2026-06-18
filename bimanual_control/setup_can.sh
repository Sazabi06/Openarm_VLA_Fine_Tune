#!/bin/bash
# CAN Interface Setup Script

echo "=============================================="
echo "CAN Interface Setup"
echo "=============================================="

# Color Definitions
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check Root Privileges
if [ "$EUID" -ne 0 ]; then 
    echo -e "${RED}Please run with sudo${NC}"
    exit 1
fi

# Install CAN Tools
echo ""
echo "[1/4] Installing CAN Tools..."
apt-get update
apt-get install -y can-utils iproute2

# Configure CAN Interface
echo ""
echo "[2/4] Configuring CAN Interface..."

# can0 - Left Arm
if ip link show can0 &> /dev/null; then
    echo "Configuring can0 (Left Arm)..."
    ip link set can0 down 2>/dev/null || true
    ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on
    echo -e "${GREEN}✓ can0 Configured${NC}"
else
    echo -e "${YELLOW}⚠ can0 not found${NC}"
fi

# can1 - Right Arm
if ip link show can1 &> /dev/null; then
    echo "Configuring can1 (Right Arm)..."
    ip link set can1 down 2>/dev/null || true
    ip link set can1 up type can bitrate 1000000 dbitrate 5000000 fd on
    echo -e "${GREEN}✓ can1 Configured${NC}"
else
    echo -e "${YELLOW}⚠ can1 not found${NC}"
fi

# Create udev rules
echo ""
echo "[3/4] Creating udev rules..."
cat > /etc/udev/rules.d/99-can.rules << 'EOF'
# CAN Device Permission Rules
SUBSYSTEM=="net", KERNEL=="can*", ACTION=="add", RUN+="/bin/ip link set %k up type can bitrate 1000000"
EOF

# Reload udev rules
udevadm control --reload-rules
udevadm trigger

echo -e "${GREEN}✓ udev rules created${NC}"

# Verify Configuration
echo ""
echo "[4/4] Verifying Configuration..."
echo ""
echo "CAN Interface Status:"
ip -details -statistics link show can0 2>/dev/null || echo "can0: Not Configured"
echo ""
ip -details -statistics link show can1 2>/dev/null || echo "can1: Not Configured"

echo ""
echo "=============================================="
echo -e "${GREEN}CAN Setup Complete!${NC}"
echo "=============================================="
echo ""
echo "Tips:"
echo "  - Use 'candump can0' to listen to CAN0 data"
echo "  - Use 'cansend can0 123#DEADBEEF' to send test data"
echo "  - CAN interfaces will auto-configure after reboot"
echo ""
