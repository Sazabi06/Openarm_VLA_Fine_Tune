# 🚀 Quick Start: OpenArm VLA 工作区搭建指南

> 本指南帮助新用户从这个备份文件夹出发，在一台新 PC 上搭建完整的 OpenArm VLA 开发环境。
> 预计总时间：2-3 小时（不含模型下载）

---

## 系统要求

| 项目 | 最低要求 | 推荐 |
|------|---------|------|
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| GPU | NVIDIA RTX 3090 (24GB) | RTX 4090/5080 (16GB+) |
| RAM | 32 GB | 64 GB |
| 存储 | 100 GB | 256 GB SSD |
| ROS | ROS 2 Humble | ROS 2 Humble |
| Python | 3.10 (system) + 3.11/3.12 (conda) | — |
| 相机 | Intel RealSense D435i + D405 | — |
| 机器人 | OpenArm V10 Bimanual | — |

---

## 这个备份里有什么？

```
Openarm_VLA_FineTune/
├── openarm_vla/                    ← VLA 推理包（SmolVLA/GR00T/pi-0.5）
│   ├── scripts/                    ← 推理、转换、诊断脚本
│   ├── openpi_integration/         ← pi-0.5 自定义代码
│   │   ├── policies/               ← 关节映射 transform（最重要的自定义代码）
│   │   ├── config_openarm_section.py ← 训练配置（需合并到 openpi/config.py）
│   │   └── norm_stats/             ← 归一化统计
│   ├── groot_scripts/              ← GR00T N1.7 测试脚本
│   └── documents/                  ← 技术报告和分析文档
├── bimanual_control/               ← 双臂控制 GUI
├── openarm_vla_mock/               ← VLA 模拟节点
├── skills/                         ← 5 个 AI Agent Skill Files
├── training_data/                  ← LeRobot 数据集样本
├── QUICK_START.md                  ← 本文件
└── README.md                       ← 项目总览
```

> **注意：** 阻抗控制器相关包（`openarm_compliance_controller`、`openarm_hw_control`、
> `openarm_torque_observer`、`patches`）**不在本文件夹**，它们在单独的仓库
> `Openarm_Impedance_Controller`。下面 Step 2 中复制这些包时，请从该仓库/文件夹获取。

---

## Step 1: 安装 ROS 2 Humble（30 分钟）

```bash
# 添加 ROS 2 源
sudo apt update && sudo apt install -y curl gnupg2 lsb-release
sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
  -o /usr/share/keyrings/ros-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] \
  http://packages.ros.org/ros2/ubuntu $(. /etc/os-release && echo $UBUNTU_CODENAME) main" \
  | sudo tee /etc/apt/sources.list.d/ros2.list > /dev/null

sudo apt update && sudo apt install -y \
  ros-humble-desktop \
  ros-humble-ros2-control \
  ros-humble-ros2-controllers \
  ros-humble-moveit \
  ros-humble-joint-trajectory-controller \
  ros-humble-joint-state-broadcaster \
  python3-colcon-common-extensions \
  python3-rosdep

sudo rosdep init && rosdep update

echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
source ~/.bashrc
```

## Step 2: Clone GitHub 仓库 + 复制备份文件（10 分钟）

```bash
mkdir -p ~/ros2_ws/src && cd ~/ros2_ws/src

# ── 你的 4 个仓库 ──
git clone https://github.com/Sazabi06/Openarm_ROS2_Impedance_Control
git clone https://github.com/Sazabi06/Openarm_VLA
git clone https://github.com/Sazabi06/Openarm_ROS2_Vision
git clone https://github.com/Sazabi06/Openarm-ROS2-robot-control

# ── 外部依赖 ──
# OpenArm 官方 ROS 包
git clone https://github.com/enactic/openarm_ros2.git

# TRAC-IK（从源码构建，ROS 2 Humble 版本）
git clone https://github.com/traclabs/trac_ik.git
```

> **注意：** 如果你的 GitHub 仓库还没推送最新代码，直接从备份硬盘复制文件到对应目录：
> ```bash
> BACKUP="/media/<你的硬盘>/Openarm_VLA_FineTune"
> cp -r "$BACKUP/openarm_compliance_controller" ~/ros2_ws/src/impedance_control/
> cp -r "$BACKUP/openarm_vla" ~/ros2_ws/src/vla/
> cp -r "$BACKUP/bimanual_control" ~/ros2_ws/src/vla/
> ```

## Step 3: 构建 ROS 2 工作区（10 分钟）

```bash
cd ~/ros2_ws

# 安装依赖
rosdep install --from-paths src --ignore-src -r -y

# 构建
colcon build --symlink-install --parallel-workers 4

# Source
echo "source ~/ros2_ws/install/setup.bash" >> ~/.bashrc
source ~/.bashrc
```

## Step 4: 设置 CAN 总线（5 分钟）

```bash
# 安装 CAN 工具
sudo apt install -y can-utils

# 启动 CAN 接口（每次开机都要跑）
sudo ip link set can0 down 2>/dev/null
sudo ip link set can1 down 2>/dev/null
sudo ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on
sudo ip link set can1 up type can bitrate 1000000 dbitrate 5000000 fd on

# 验证
ip -details link show can0 | grep "UP"
```

## Step 5: 安装 VLA 推理环境（30 分钟）

### 5a: pi-0.5（推荐，最成熟的路径）

```bash
# 安装 uv（Python 包管理器）
curl -LsSf https://astral.sh/uv/install.sh | sh

# Clone OpenPi
cd ~ && git clone https://github.com/Physical-Intelligence/openpi.git
cd ~/openpi && uv sync

# ★ 关键：安装你的自定义文件 ★
BACKUP="/media/<你的硬盘>/Openarm_VLA_FineTune/openarm_vla"

# 复制 policy transform 文件
cp "$BACKUP/openpi_integration/policies/openarm_policy.py" \
   ~/openpi/src/openpi/policies/
cp "$BACKUP/openpi_integration/policies/openarm_single_policy.py" \
   ~/openpi/src/openpi/policies/

# 合并训练配置到 config.py
# 打开 config_openarm_section.py，把内容追加到
# ~/openpi/src/openpi/training/config.py 的 TrainConfig 列表末尾
cat "$BACKUP/openpi_integration/config_openarm_section.py"
# ↑ 阅读后手动合并到 config.py

# 复制自定义脚本
cp "$BACKUP/openpi_integration/fake_hw_client.py" ~/openpi/scripts/
cp "$BACKUP/openpi_integration/openarm_realrobot_inference.py" ~/openpi/scripts/
cp "$BACKUP/openpi_integration/openarm_policy_client.py" ~/openpi/scripts/

# 下载社区 checkpoint（需要 HuggingFace 账号）
python3 -c "
from huggingface_hub import snapshot_download
snapshot_download(
    repo_id='AiSaurabhPatil/openarm-pi05-finetuned',
    local_dir='./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000'
)
"
```

### 5b: GR00T N1.7（可选）

```bash
cd ~ && git clone https://github.com/NVIDIA/Isaac-GR00T.git
cd ~/Isaac-GR00T && pip install -e .

# 复制自定义脚本
cp "$BACKUP/groot_scripts/"*.py ~/Isaac-GR00T/

# GR00T 模型权重需要在 HuggingFace 申请访问权限：
# https://huggingface.co/nvidia/GR00T-N1.7-3B
```

### 5c: SmolVLA（可选，最小模型）

```bash
# 创建 conda 环境
conda create -n lerobot python=3.10 -y
conda activate lerobot
pip install lerobot
```

## Step 6: 安装 Skill Files（1 分钟）

```bash
mkdir -p ~/.gemini/antigravity/skills/
cp -r "$BACKUP/../skills/"* ~/.gemini/antigravity/skills/
```

这样 Antigravity AI agent 在处理 OpenArm 相关任务时，会自动读取这些知识文件。

---

## 验证安装

### 验证 1: ROS 2 + 阻抗控制（仿真）
```bash
# 启动仿真
ros2 launch openarm_bringup openarm.bimanual.launch.py use_fake_hardware:=true

# 另一个终端：检查 topic
ros2 topic list | grep -E "joint_states|impedance"
# 应该看到 /joint_states 和 /impedance_phase
```

### 验证 2: 相机
```bash
ros2 launch openarm_vision camera_bringup.launch.py mode:=real use_rviz:=false
ros2 topic hz /camera/camera/color/image_raw
# 应该显示 ~30 Hz
```

### 验证 3: pi-0.5 推理
```bash
cd ~/openpi
uv run python scripts/serve_policy.py \
  --default-prompt="Pick up the object" \
  policy:checkpoint \
  --policy.config=pi05_openarm \
  --policy.dir=./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000
# 应该显示 "listening on 0.0.0.0:8000"
```

---

## 常见问题

| 问题 | 解决 |
|------|------|
| `CAN timeout` | 检查 CAN 接口是否 UP：`ip link show can0` |
| `torchcodec` 冲突 | 设置 `LD_PRELOAD` 为正确的 libnccl.so.2 路径 |
| `sm_120 not compatible` | RTX 50 系列需要最新 CUDA 驱动 |
| 左臂 J1 偏移 | 检查 XACRO 里的 `motor_offset1` 参数 |
| `colcon build` 失败 | 先跑 `rosdep install --from-paths src --ignore-src -r -y` |

更多问题请查阅 `skills/` 目录下对应的 SKILL.md 文件。

---

## 项目架构速览

```
┌─────────────────────────────────────────────┐
│  VLA 模型（大脑）                              │
│  SmolVLA(450M) / pi-0.5(3B) / GR00T(3B)    │
│  输出：关节角度目标                             │
├─────────────────────────────────────────────┤
│  UDP/WebSocket Bridge                        │
│  vla_server.py ←→ vla_bridge_node.py         │
│  隔离 conda ML 环境 和 ROS 2 环境              │
├─────────────────────────────────────────────┤
│  Compliance Controller（脊髓）               │
│  τ = τ_ff + Kp·(q_des-q) + Kd·(dq_des-dq) │
│  100Hz C++ 实时控制                           │
├─────────────────────────────────────────────┤
│  Hardware Interface（身体）                   │
│  CAN-FD → DaMiao QDD 电机                    │
│  can0 = 右臂, can1 = 左臂                    │
└─────────────────────────────────────────────┘
```

---

## 你的 GitHub 仓库

| 仓库 | 内容 |
|------|------|
| [Openarm_ROS2_Impedance_Control](https://github.com/Sazabi06/Openarm_ROS2_Impedance_Control) | 阻抗控制器 + teach mode + 数据采集 |
| [Openarm_VLA](https://github.com/Sazabi06/Openarm_VLA) | SmolVLA/GR00T/pi-0.5 推理 + 训练管线 |
| [Openarm_ROS2_Vision](https://github.com/Sazabi06/Openarm_ROS2_Vision) | 相机 + YOLO + 手眼标定 |
| [Openarm-ROS2-robot-control](https://github.com/Sazabi06/Openarm-ROS2-robot-control) | 基础硬件驱动 + MoveIt 配置 |

---

*最后更新：2026-06-05 | 创建者：Agent-O (Orchestrator)*
