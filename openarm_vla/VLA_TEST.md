# VLA Pipeline — Test Plan (VLA-test)

> Step-by-step verification for the Phase 3 VLA pipeline.
> Each test includes exact commands, expected output, and pass/fail criteria.

This document is divided into four parts:

| Part | Environment | Hardware | Tests |
|------|-------------|----------|-------|
| **[Part 1](#part-1-build--import-verification)** | Build only (no hardware) | No robot needed | VLA-1 through VLA-3 |
| **[Part 2](#part-2-can-calibration)** | CAN only (ROS 2 stopped) | Robot powered, no cameras | VLA-4 |
| **[Part 3](#part-3-data-collection-pipeline)** | Full robot + cameras | OpenArm + D435i + controllers | VLA-5 through VLA-8 |
| **[Part 4](#part-4-inference-dry-run)** | GPU test (no robot needed) | GPU only | VLA-9 through VLA-10 |

> [!IMPORTANT]
> **Run parts in order.** Part 2 requires stopping ROS 2 (one-time CAN calibration).
> After Part 2, restart ROS 2 and continue with Parts 3-4.

> [!WARNING]
> **Part 2 temporarily stops ROS 2.** The robot arm will lose gravity compensation for ~2 minutes.
> Ensure the arm is in a safe position (near home) before stopping ROS 2.
> If the arm is loaded, support it manually during calibration.

---

## Prerequisites

### Conda Environment (installed by Agent-C2)

```bash
# Activate LeRobot environment (do this in EVERY terminal that needs lerobot)
export PATH="$HOME/miniforge3/envs/lerobot/bin:$HOME/miniforge3/bin:$PATH"
eval "$(conda shell.bash hook)"
conda activate lerobot
```

### ROS 2 Environment (standard, for Parts 1, 3, 4)

```bash
# Source ROS 2 (do this in EVERY terminal that needs ROS 2)
source /opt/ros/humble/setup.bash
source ~/ros2_ws/install/setup.bash
```

---

# Part 1: Build & Import Verification

> No robot or cameras needed. Tests software installation only.

---

## VLA-1: Package Build

**Goal**: The `openarm_vla` package compiles cleanly.

```bash
cd ~/ros2_ws
source /opt/ros/humble/setup.bash
source install/setup.bash
colcon build --packages-select openarm_vla --symlink-install 2>&1
```

**Expected**:
```
Starting >>> openarm_vla
Finished <<< openarm_vla [~1s]
Summary: 1 package finished [~1s]
```

**Pass**: Exit code 0, no `error:` lines.

---

## VLA-2: Package Registration

**Goal**: Package is installed and all executables are available.

```bash
# Check package is registered
ros2 pkg list | grep openarm_vla

# Check all executables
ros2 pkg executables openarm_vla
```

**Expected**:
```
openarm_vla
openarm_vla vla_inference_node
openarm_vla vla_action_executor
```

**Pass**: Both executables listed.

---

## VLA-3: LeRobot + SmolVLA Import Verification

**Goal**: LeRobot and SmolVLA are importable in the conda environment.

```bash
# Must use conda python, NOT system python
export PATH="$HOME/miniforge3/envs/lerobot/bin:$PATH"

python3 -c "
from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy
from lerobot.policies.smolvla.configuration_smolvla import SmolVLAConfig
from lerobot.__version__ import __version__
import torch
print(f'LeRobot version: {__version__}')
print(f'SmolVLA import: OK')
print(f'PyTorch: {torch.__version__}')
print(f'CUDA: {torch.cuda.is_available()}')
if torch.cuda.is_available():
    print(f'GPU: {torch.cuda.get_device_name(0)}')
    print(f'VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB')
print('ALL CHECKS PASSED')
"
```

**Expected**:
```
LeRobot version: 0.5.2
SmolVLA import: OK
PyTorch: 2.10.0+cu128
CUDA: True
GPU: NVIDIA GeForce RTX 5080 Laptop GPU
VRAM: 16.6 GB
ALL CHECKS PASSED
```

**Pass**: All lines print without errors. CUDA = True.

---

# Part 2: CAN Calibration

> **ONE-TIME ONLY.** This calibrates the arm motors for LeRobot.
> Calibration data is saved to `~/.cache/lerobot/calibration/` and never needs to repeat
> unless you physically replace motors.

---

## VLA-4: LeRobot CAN Calibration

**Goal**: Calibrate right arm motors so LeRobot knows joint zero positions.

### Hardware required

| Item | Status | Check |
|------|--------|-------|
| Robot arm | **Must be powered ON** | Green power LED on the PSU |
| CAN cables | **Must be connected** | USB-CAN adapters plugged into laptop |
| ROS 2 | **Must be STOPPED** | `ros2 node list` returns empty/error |
| Cameras | Not needed | — |

> [!IMPORTANT]
> **You need the real robot connected and powered for this test.**
> The calibration tool talks directly to the DaMiao motors over CAN.
> No ROS 2 should be running — your current state (empty `ros2 node list`) is correct.

### Run everything below in ONE terminal (e.g., Terminal 8)

#### Step 4a: Verify ROS 2 is stopped (you already did this ✓)

```bash
ros2 node list 2>&1
# Expected: empty output or error — this means ROS 2 is stopped. ✓
```

#### Step 4b: Reset CAN interfaces

```bash
# Bring down CAN (clean state)
sudo ip link set can0 down 2>/dev/null
sudo ip link set can1 down 2>/dev/null

# Bring up CAN-FD (1Mbps nominal, 5Mbps data)
sudo ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on
sudo ip link set can1 up type can bitrate 1000000 dbitrate 5000000 fd on

# Verify both are UP
ip -details link show can0 | head -3
ip -details link show can1 | head -3
# Expected: both show "UP,LOWER_UP" and "<FD>"
```

#### Step 4c: Verify CAN is ready

```bash
# Quick check: is the CAN interface active?
ip -brief link show can0
# Expected: "can0   UP"
#
# NOTE: DaMiao motors do NOT broadcast spontaneously.
# `candump can0` will show NO output — this is NORMAL.
# The motors only respond when a controller sends them a command.
# The real connectivity test is running lerobot-calibrate (next step).
```

#### Step 4d: Run LeRobot calibration

```bash
# Activate conda environment
export PATH="$HOME/miniforge3/envs/lerobot/bin:$HOME/miniforge3/bin:$PATH"
eval "$(conda shell.bash hook)"
conda activate lerobot

# Run calibration for right arm
# The tool will ask you to move joints to specific positions
# Follow the on-screen instructions carefully
lerobot-calibrate \
  --robot.type=openarm_follower \
  --robot.port=can0 \
  --robot.side=right \
  --robot.id=openarm_right
```

**Expected**: The calibration tool will:
1. Connect to motors via CAN
2. Ask you to move each joint to limit positions
3. Record zero offsets
4. Save calibration file

> [!TIP]
> If calibration fails with "CAN timeout" or "No motor response":
> 1. Check robot power supply is ON
> 2. Check CAN USB adapter is plugged in
> 3. Run `candump can0` in another terminal to verify frames
> 4. Try `sudo ip link set can0 down && sudo ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on`

#### Step 4e: Verify calibration was saved

```bash
cat ~/.cache/huggingface/lerobot/calibration/robots/openarm_follower/openarm_right.json
```

**Pass**: File exists with joint zero offsets.

#### Step 4f: Restart CAN and ROS 2 for Part 3

After calibration succeeds, restart CAN and launch ROS 2 for the remaining tests:

```bash
# IMPORTANT: Exit conda first! ROS 2 needs system Python 3.10, not conda's 3.12
conda deactivate

# Reset CAN for ROS 2
sudo ip link set can0 down 2>/dev/null
sudo ip link set can1 down 2>/dev/null
sudo ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on
sudo ip link set can1 up type can bitrate 1000000 dbitrate 5000000 fd on

# Launch ROS 2 (this terminal becomes Terminal 1 for Part 3)
source /opt/ros/humble/setup.bash
source ~/ros2_ws/install/setup.bash
ros2 launch openarm_vision camera_bringup.launch.py mode:=real use_rviz:=false
```

**Pass**: ROS 2 launches normally, robot arm regains gravity compensation.

---

# Part 3: Data Collection Pipeline

> Full robot + cameras required. ROS 2 must be running.

> [!IMPORTANT]
> Part 3 requires 4 terminals:
> - **Terminal 1**: ROS 2 bringup with cameras (`camera_bringup.launch.py`)
> - **Terminal 2**: Compliance controller (right arm)
> - **Terminal 3**: Impedance profile manager
> - **Terminal 4**: Test commands
>
> Camera topics (verified):
> - Head: `/camera/camera/color/image_raw` (D435i, serial 243122070766)
> - R-Wrist: `/right_wrist_camera/color/image_raw` (D405, serial 335122273029)

### Part 3 Setup (run before VLA-5)

**Terminal 1** — CAN + ROS 2 + Cameras:
```bash
# Reset CAN
sudo ip link set can0 down 2>/dev/null && sudo ip link set can1 down 2>/dev/null
sudo ip link set can0 up type can bitrate 1000000 dbitrate 5000000 fd on
sudo ip link set can1 up type can bitrate 1000000 dbitrate 5000000 fd on

# Launch ROS 2 with cameras
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_vision camera_bringup.launch.py mode:=real use_rviz:=false
```

Wait for: `RealSense Node Is Up!` for both cameras.

**Terminal 2** — Compliance controllers (both arms):
```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_compliance_controller compliance.launch.py side:=right &
sleep 2
ros2 launch openarm_compliance_controller compliance.launch.py side:=left
```

Wait for: `Configured and activated right_compliance_controller` AND `left_compliance_controller`

**Terminal 3** — Impedance profile manager:
```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/impedance_profile_manager.py \
  --ros-args -p side:=right
```

**Verify cameras** (Terminal 4):
```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/camera_viewer.py
```

**Pass**: Both HEAD (D435i) and R_WRIST (D405) show live images. Press `q` to close.

---

## VLA-5: Teach Mode Activation

**Goal**: Arm enters teach mode (Kp=kp_min, gravity comp active, arm feels "weightless").

**Terminal 4** — Enable teach mode:
```bash
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "teach"}'
```

**Manual check**: Gently push the right arm by hand.
- It should move easily with minimal resistance ("weightless" feeling)
- It should NOT fall (gravity compensation via tau_ff is active)
- Gripper should also be free (can be opened/closed by hand)

**Verify gains are at teach values**:
```bash
ros2 topic echo /right_compliance_controller/gains --once
# Expected: J4 kp ≈ 3.0 (kp_min), J1-J3 ≈ 12.0, J5-J7 ≈ 2.0
```

**Exit teach mode**:
```bash
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "transit"}'
```

**Pass**: Arm moves freely by hand, does not fall, gripper floats, gains match teach profile.

> [!WARNING]
> **Do NOT leave teach mode unattended.** The arm is soft and may drift slowly.
> Always restore transit mode when done testing.

> [!TIP]
> For a GUI-based teach mode, use the impedance GUI instead:
> ```bash
> python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/impedance_gui.py
> ```
> Click the 🎓 button to toggle teach mode. See `Enable_Teaching_Biarm.md` for details.

---

## VLA-6: Record a Test Episode

**Goal**: Record one drag-to-teach episode (joints + head camera + wrist camera).

**First, ensure teach mode is active** (from VLA-5).

**Terminal 4** — Start recording:
```bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/record_episode.py \
  --task "Pick up the bottle" \
  --side right
```

**Recording procedure**:
1. Place a bottle on the table in front of the robot
2. Press `s` to start recording
3. Physically drag the right arm toward the bottle (~5-10 seconds)
4. Press `e` to end the episode
5. Repeat steps 2-4 for **3 episodes total**
6. Press `q` to quit

### Verify saved data

```bash
# Check episode was saved
ls ~/lerobot_data/episode_0000/
# Expected: joints.csv  head_cam/  wrist_cam/  metadata.json

# Check joint data
head -3 ~/lerobot_data/episode_0000/joints.csv

# Check images
ls ~/lerobot_data/episode_0000/head_cam/ | wc -l
ls ~/lerobot_data/episode_0000/wrist_cam/ | wc -l

# Check metadata
cat ~/lerobot_data/episode_0000/metadata.json
```

**Pass**: All files exist, CSV has data, image counts ≈ frame count, metadata is valid JSON.

---

## VLA-7: Replay a Recorded Episode

**Goal**: Replay the recorded episode — robot repeats the recorded motion.

**First, exit teach mode**:
```bash
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "transit"}'
```

**Terminal 4** — Replay:
```bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/replay_episode.py \
  --episode 0 --side right
```

**Manual check**: The robot should repeat approximately the same motion you recorded.
- The trajectory should look smooth (no sudden jerks)
- End position should be near where you ended the recording

**Pass**: Robot replays motion smoothly, visually matches the recording.

---

## VLA-8: Convert to LeRobot Dataset

**Goal**: Convert recorded episodes to LeRobot v3 format.

```bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/convert_to_lerobot.py \
  --input ~/lerobot_data \
  --output ~/lerobot_dataset \
  --repo-id local/openarm_bottle_pickup
```

### Verify dataset structure

```bash
# Check directory structure
find ~/lerobot_dataset -type f | sort
# Expected:
#   data/train.jsonl  (or train-00000-of-00001.parquet if pandas is installed)
#   meta/episodes.jsonl
#   meta/info.json
#   meta/tasks.jsonl

# Check metadata
cat ~/lerobot_dataset/meta/info.json | python3 -m json.tool | head -20
```

**Pass**: Data file + 3 metadata files created, `total_frames` matches recording, `codebase_version` is `"3.0"`.

---

# Part 4: Inference Dry Run

> GPU only, no robot motion. Tests that the model loads and runs inference.

---

## VLA-9: SmolVLA Model Load + VRAM Check

**Goal**: SmolVLA loads on the RTX 5080 without OOM.

**Terminal 5** (lerobot conda env — already activated from VLA-8):

```bash
export PATH="$HOME/miniforge3/bin:$PATH"
eval "$(conda shell.bash hook)"
conda activate lerobot

python3 -c "
import torch
import time

print('=== SmolVLA Model Load Test ===')
print(f'PyTorch: {torch.__version__}')
print(f'CUDA available: {torch.cuda.is_available()}')
if torch.cuda.is_available():
    print(f'GPU: {torch.cuda.get_device_name(0)}')
    total = torch.cuda.get_device_properties(0).total_memory / 1e9
    print(f'VRAM Total: {total:.1f} GB')

print()
print('Loading SmolVLA policy...')
t0 = time.time()

from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy
from lerobot.policies.smolvla.configuration_smolvla import SmolVLAConfig

config = SmolVLAConfig()
policy = SmolVLAPolicy(config)
print(f'Policy loaded in {time.time()-t0:.1f}s')

# Move to GPU
print('Moving to GPU (bfloat16)...')
t1 = time.time()
policy = policy.to(dtype=torch.bfloat16, device='cuda')
print(f'GPU transfer in {time.time()-t1:.1f}s')

used = torch.cuda.memory_allocated() / 1e9
total = torch.cuda.get_device_properties(0).total_memory / 1e9
print(f'VRAM used: {used:.1f} GB / {total:.1f} GB')
print(f'VRAM remaining: {total - used:.1f} GB')

if used < total * 0.8:
    print('✅ VRAM OK — sufficient headroom')
else:
    print('⚠️  VRAM tight — may need optimization')
"
```

**Pass**: SmolVLA loads without OOM, VRAM usage < 80% of total.

---

## VLA-10: Inference Node Dry Run

**Goal**: VLA inference node starts, publishes topics.

**Terminal 4** (ROS 2 env):

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 run openarm_vla vla_inference_node \
  --ros-args -p dry_run:=true -p inference_hz:=10.0
```

**Terminal 5** (or any other ROS 2 terminal):
```bash
# Check node is running
ros2 node list | grep vla

# Check topics are published
ros2 topic list | grep vla
```

**Pass**: Node starts without crash, topics are published, status shows RUNNING.

---

# Summary & Next Steps

## Test Results Template

| Test | Status | Notes |
|------|--------|-------|
| VLA-1 Package Build | ✅ PASS | |
| VLA-2 Package Registration | ✅ PASS | |
| VLA-3 SmolVLA Imports | ✅ PASS | |
| VLA-4 CAN Calibration | ✅ PASS | |
| VLA-5 Teach Mode | ✅ PASS | Both arms float freely, gravity comp active |
| VLA-6 Record Episode | ✅ PASS | 6 episodes, head + wrist cameras captured |
| VLA-7 Replay Episode | ✅ PASS | Arm + gripper replay working |
| VLA-8 Convert Dataset | ✅ PASS | 6894 frames, Parquet format (needs conda env) |
| VLA-9 SmolVLA Model Load | ✅ PASS | VRAM: 0.9 GB / 16.6 GB |
| VLA-10 Inference Dry Run | ✅ PASS | Node + topics published |

## After All Tests Pass

1. **Tell Agent-O** → Phase 3 Gate Review
2. **Record 50 episodes** → for SmolVLA fine-tuning
3. **Train SmolVLA** → `lerobot-train` (~4 hours on RTX 5080)
4. **Deploy** → switch from `dry_run:=true` to `dry_run:=false`

## Dual Camera Status

| Camera | Serial | Topic | Status |
|--------|--------|-------|--------|
| D435i Head | 243122070766 | `/camera/camera/color/image_raw` | ✅ Verified |
| D405 R-Wrist | 335122273029 | `/right_wrist_camera/color/image_raw` | ✅ Verified |
| D405 L-Wrist | (not connected) | — | Pending |

