# GR00T N1.7 v2 Inference — Step-by-Step Walkthrough

## Status

| Item | Status |
|------|--------|
| Checkpoint | `checkpoint-500-v2` — trained on corrected `[J1..J7, Grip]` data |
| Action mode | ✅ `use_relative_action=True` — model predicts deltas, converted to absolute |
| Normalization | ✅ Stats from OUR dataset (not inherited from base humanoid) |
| Joint ordering | ✅ Verified end-to-end — pipeline is correct |
| Action horizon | ✅ All 16 steps sent (step[15] has 8× bigger delta than step[0]) |
| Local env | `gr00t` conda env (miniforge3) with GPU support |

---

## Architecture

```
┌─────────────────────────┐        UDP :5555         ┌─────────────────────────┐
│  gr00t_inference.py      │  ── action chunks ──►   │  groot_rviz_bridge.py   │
│  (Terminal 3: conda)     │  ◄── joint feedback ──  │  (Terminal 2: ROS2)     │
│                          │        UDP :5556         │                         │
│  • Loads checkpoint      │                          │  Phase A: → RViz        │
│  • Captures cameras      │                          │  Phase B: → Real robot  │
│  • Runs inference        │                          │                         │
└─────────────────────────┘                          └─────────────────────────┘
```

---

# Phase A: RViz Simulation Test

> **Goal**: Verify the model produces correct joint motions by watching a virtual bimanual
> robot move in RViz. No hardware needed.

You need **3 terminals**.

---

## Step A1: Launch RViz with Bimanual OpenArm (Terminal 1)

> **Terminal 1** — ROS2 environment

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash

# Launch bimanual RViz
ros2 launch openarm_description display_openarm.launch.py arm_type:=v10 bimanual:=true
```

> A slider GUI window will open — **close it immediately** (click X).
> It conflicts with the bridge which also publishes `/joint_states`.
> Or kill it: `pkill -f joint_state_publisher_gui`

✅ You should see the bimanual OpenArm V10 in RViz.

---

## Step A2: Start RViz Bridge (Terminal 2)

> **Terminal 2** — ROS2 environment

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash

# Bridge receives action chunks via UDP and publishes /joint_states to RViz
python3 ~/ros2_ws/src/vla/openarm_vla/scripts/groot_rviz_bridge.py --side right
```

✅ You should see:
```
GR00T RViz Bridge started (side=right)
  Joints: ['openarm_right_joint1', ..., 'openarm_right_joint7']
  Listening on UDP :5555
```

---

## Step A3: Run GR00T Inference — Dry Run (Terminal 3)

> **Terminal 3** — Conda environment (NOT ROS2)

```bash
source ~/miniforge3/etc/profile.d/conda.sh
conda activate gr00t
export LD_PRELOAD=$HOME/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2
cd ~/Isaac-GR00T

# DRY RUN: no cameras needed — uses zero images, state-only inference
python3 ~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py \
  --checkpoint ~/gr00t_checkpoints/checkpoint-500-v2 \
  --instruction "Pick up the bottle" \
  --dry-run
```

> Model loads in ~5s on GPU. Each inference chunk runs at ~7 Hz.

---

## Step A4: What to Look For

In RViz, the **right arm** should start moving after ~30s:

| Joint | Expected Direction | Description |
|-------|-------------------|-------------|
| J1 (base) | Slightly negative | Rotating to reach |
| J2 (shoulder) | Positive | Lifting forward |
| J6 (wrist rot) | Positive | Wrist orientation |
| J7 (wrist flex) | Positive | Extending |
| Left arm | **No motion** | Stays at home |

**If the arm jumps wildly or moves in obviously wrong directions → Ctrl+C immediately.**

Each chunk sends 4 waypoints. After ~30s you'll see the next chunk. Watch for:
- ✅ Smooth, coherent motion trajectory
- ✅ Joint directions matching the table above
- ❌ Sudden jumps to extreme positions = problem
- ❌ All joints going to zero = model not learned

---

## Step A5: Test with Live Cameras (Optional)

If dry-run looks good, test with real cameras (no `--dry-run`):

```bash
# Terminal 3 (conda) — with cameras
CUDA_VISIBLE_DEVICES="" python3 ~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py \
  --checkpoint ~/gr00t_checkpoints/checkpoint-500-v2 \
  --instruction "Pick up the bottle" \
  --head-serial 243122070766 \
  --wrist-serial 335122273029
```

Place a bottle in front of the camera to see if the model reacts to visual input.

---

# Phase B: Real Robot Test (Bimanual)

> **CAUTION:** Only proceed after Phase A looks correct in RViz!
> Ensure compliance controller is in **slow mode** with conservative gains.

### Prerequisites Checklist

- [ ] Both arms powered on and homed
- [ ] E-stop accessible
- [ ] Both cameras connected (D435i head + D405 wrist)

You need **4 terminals**.

---

## Step B1: Bimanual Robot Bringup (Terminal 1)

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_bringup openarm.bimanual.launch.py
```

Wait for: `All controllers loaded and started`

---

## Step B2: Compliance Controller (Terminal 2)

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_compliance_controller compliance.launch.py
```

Verify the robot is compliant (easy to push by hand).

---

## Step B3: VLA Bridge — Receives Actions, Sends to Robot (Terminal 3)

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 run openarm_vla vla_bridge_node --ros-args -p side:=right -p dry_run:=false
```

> This bridge receives action chunks from the inference server via UDP
> and publishes them to the robot's joint trajectory controller.
> **Without this bridge, the robot will NOT move.**

---

## Step B4: Verify Cameras (Terminal 5 — optional)

```bash
source ~/miniforge3/etc/profile.d/conda.sh
conda activate gr00t
python3 ~/ros2_ws/src/vla/openarm_vla/scripts/camera_check.py \
  --head-serial 243122070766 --wrist-serial 335122273029
```

Press `q` to quit. **Close this before starting inference** (cameras can't be shared).

---

## Step B5: GR00T Inference — LIVE (Terminal 4)

```bash
source ~/miniforge3/etc/profile.d/conda.sh
conda activate gr00t
export LD_PRELOAD=$HOME/miniforge3/envs/gr00t/lib/python3.10/site-packages/nvidia/nccl/lib/libnccl.so.2
cd ~/Isaac-GR00T

python3 ~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py \
  --checkpoint ~/gr00t_checkpoints/checkpoint-500-v2 \
  --instruction "Pick up the bottle" \
  --ema-alpha 0.5 \
  --action-scale 1.0 \
  --head-serial 243122070766 \
  --wrist-serial 335122273029
```

**What to watch in the output:**
- `action[ 0] Δ=0.08` — tiny (just next frame, normal)
- `action[15] Δ=0.5+` — big (reaching trajectory at 0.5s horizon)
- All 16 steps are sent per chunk
- Training-range clamping prevents OOD extrapolation

**Tuning:**
- `--action-scale 1.0`: No amplification needed
- `--ema-alpha 0.5`: Heavy smoothing to dampen J2/J3 oscillation

---

## Step B6: Safety During Live Test

1. **Keep hand on E-stop** at all times
2. Watch for self-collision (arms hitting each other or the table)
3. **Ctrl+C** Terminal 4 (inference) to stop all new actions
4. If robot moves too fast → lower `--action-scale`
5. If robot barely moves → increase `--action-scale`
6. If robot oscillates → lower `--ema-alpha` to 0.3

---

## Step B5: Evaluation Criteria

| Criterion | Pass | Fail |
|-----------|------|------|
| Arm reaches toward bottle | ✅ | ❌ Moves away |
| No self-collision | ✅ | ❌ Arms collide |
| Smooth trajectory | ✅ | ❌ Jerky/jumping |
| Gripper opens near bottle | ✅ | ❌ Never opens |
| Correct arm moves (right) | ✅ | ❌ Left arm moves |

---

# Appendix: Code Changes for v2

### `gr00t_inference.py`
- **Removed** old permutation hack (`[grip, J1..J6]` → `[J1..J7]`)
- Model now receives and outputs correct `[J1..J7]` ordering directly
- Default checkpoint updated to `checkpoint-500-v2`

### `diagnose_model.py`
- Added CPU fallback when CUDA is unavailable (RTX 5080)
- Patches `flash_attention_2` → `eager` for CPU inference

### `qwen3_backbone.py` (Isaac-GR00T)
- Added CPU detection to force eager attention when CUDA unavailable

---

# Diagnosis: Why Inference Quality Is Poor

## Root Cause #1: Frozen Vision Backbone (CRITICAL)

The training config froze the vision encoder:
```yaml
tune_visual: false   # ← 1.5B params (48.5%) completely frozen
tune_llm: false      # ← LLM backbone frozen too
tune_projector: true  # ← Only projector trained
tune_diffusion_model: true  # ← Only DiT action head trained
```

The frozen vision encoder produces features designed for the pre-trained Cosmos-Reason2-2B
model (trained on humanoid data). When given OpenArm camera images, these features don't
match what the action head expects → garbage predictions on live cameras.

## Root Cause #2: Insufficient Training Coverage

| Metric | Value |
|--------|-------|
| Dataset | 50 episodes, 31,767 frames, 17.6 min |
| Training steps | 500 |
| Epochs over data | **0.13 – 0.50** (batch 8–32) |

The model hasn't even seen half the training data. Low training loss = overfitting to
the subset it saw.

## Retraining Recommendation

Set these in the training config:
```yaml
tune_visual: true    # ← UNFREEZE vision backbone
tune_llm: false      # ← Keep LLM frozen (saves VRAM)
```
Train for **2000+ steps** to ensure 2-3 full epochs.

# Troubleshooting

| Problem | Solution |
|---------|----------|
| `FlashAttention2 not available on CPU` | Set `CUDA_VISIBLE_DEVICES=""` before running |
| `sm_120 not compatible` | Use `CUDA_VISIBLE_DEVICES=""` for CPU mode |
| RViz shows no robot | Check `display_vla.launch.py` loaded correctly |
| Bridge says "no data" | Inference script not running or crashed |
| Model loads but no actions appear | Check UDP ports (5555/5556) aren't blocked |
| `ModuleNotFoundError: gr00t` | Wrong conda env — use `gr00t_local` |
| Inference takes >60s | Normal on CPU; use GPU Docker for real-time |

---

# File Locations

| File | Path |
|------|------|
| Checkpoint | `~/gr00t_checkpoints/checkpoint-500-v2/` |
| Inference server | `~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py` |
| RViz bridge | `~/ros2_ws/src/vla/openarm_vla/scripts/groot_rviz_bridge.py` |
| Diagnostic | `~/ros2_ws/src/vla/openarm_vla/scripts/diagnose_model.py` |
| Display launch | `~/ros2_ws/src/vla/openarm_vla/launch/display_vla.launch.py` |
| Training data | `~/lerobot_data/episode_0000/` |
| Isaac-GR00T | `~/Isaac-GR00T/` |
