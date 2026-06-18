# Research Analysis: TipTop, GR00T N1.7, GEAR-SONIC

**Date**: 2026-05-08  
**Context**: Evaluating 3 new technologies against our OpenArm VLA+VIC project  
**Current plan**: SmolVLA → drag-to-teach → LeRobot dataset → fine-tune → VIC safety layer

---

## High-Level Verdict

| Technology | Relevant? | Adopt? | Why / Why Not |
|------------|-----------|--------|---------------|
| **TiPToP** | 🟡 Interesting | ❌ No (for now) | Zero-training TAMP system — completely different paradigm from VLA. Powerful but Franka-centric, pick-and-place only. |
| **GR00T N1.7** | 🟢 Highly relevant | ✅ Yes — **replace SmolVLA** | 3B params, LeRobot-native, Apache 2.0, 16GB VRAM fits RTX 5080, cross-embodiment, supports `NEW_EMBODIMENT` fine-tuning with our exact data format. |
| **GEAR-SONIC** | 🔴 Not relevant | ❌ No | Humanoid whole-body control (walking, running). Not applicable to 7-DOF table-top arms. |

---

## 1. TiPToP — Task and Motion Planning

**What it is**: A modular TAMP system from MIT that combines VLMs (Gemini), stereo depth (FoundationStereo), grasp detection (M2T2), and GPU-parallel motion planning (cuRobo/cuTAMP) to do multi-step pick-and-place **with zero training and zero demonstrations**.

**Key claim**: Matches or outperforms π₀.₅-DROID (fine-tuned on 350 hours of data) on 28 tabletop tasks — with literally no robot data.

### Why it's interesting for us
- Uses **cuRobo** for motion planning (GPU-accelerated IK + collision-free trajectories)
- Modular: perception, planning, execution are separated
- Zero-shot — no data collection needed
- Supports adding new embodiments (they have UR5 + Franka already)

### Why we should NOT adopt it now

1. **Wrong paradigm for our goals**: TiPToP is a classical TAMP system — perception → symbolic planning → motion planning → execution. Our project is explicitly building a **VLA-based** system with learned impedance control. TiPToP doesn't learn from demonstrations at all.

2. **Franka/DROID hardware assumption**: TiPToP is built for Franka + Robotiq + DROID stereo camera. Porting to OpenArm with DaMiao motors + CAN FD bus requires:
   - Writing a new robot client (replacing `bamboo-franka-client`)
   - Creating cuRobo collision sphere configs for OpenArm
   - Calibrating the wrist stereo camera (we use D405 mono, not stereo)
   - Porting the Bamboo controller to ROS 2 / our compliance controller

3. **Limited to pick-and-place**: Cannot do stacking, in-hand manipulation, or contact-rich tasks (exactly what our VIC layer is for).

4. **Non-commercial license on key deps**: cuRobo, cuTAMP, M2T2, FoundationStereo are all NVIDIA Source Code License (research only).

5. **Single-arm only**: No bimanual support. We have bimanual OpenArm.

### Keep on radar?
**Yes — specifically cuRobo**. If we ever need GPU-accelerated collision-free motion planning (Phase 4 MoveIt Servo replacement), cuRobo could be the right tool. But the full TiPToP pipeline is not our path.

---

## 2. GR00T N1.7 — This Changes Our Plan ⚡

**What it is**: NVIDIA's open VLA foundation model — a 3B-parameter vision-language-action model that takes multimodal input (cameras + language + state) and outputs continuous actions via a diffusion transformer head. Apache 2.0 licensed. 7k GitHub stars.

### Why this is a game-changer for us

| Feature | SmolVLA (current plan) | GR00T N1.7 |
|---------|----------------------|------------|
| **Parameters** | 450M | 3B |
| **VRAM (inference)** | ~1.5 GB | 16 GB (fits RTX 5080) |
| **Pretraining data** | LeRobot datasets | 20K hours human video + diverse robot data |
| **Cross-embodiment** | Limited | ✅ Explicit — DROID, LIBERO, SimplerEnv, humanoids, **NEW_EMBODIMENT** |
| **Action space** | Joint positions | **Relative EEF** (delta poses) — better generalization |
| **Action horizon** | Varies | 16-step chunking with diffusion denoising |
| **Data format** | LeRobot v3 | LeRobot v2 + `modality.json` (conversion script provided: `convert_v3_to_v2.py`) |
| **Fine-tuning** | LeRobot `lerobot-train` | `launch_finetune.py` with modality config |
| **Inference** | Custom node | **Policy API** — `Gr00tPolicy` with server-client ZMQ architecture |
| **TensorRT** | ❌ | ✅ Full ONNX → TRT export pipeline |
| **License** | Apache 2.0 | Apache 2.0 (code + weights) |

### Critical finding: `NEW_EMBODIMENT` fine-tuning

GR00T explicitly supports adding custom robots through:
1. Define a `modality.json` mapping your state/action keys (e.g., `single_arm: [joint1...joint7]`, `gripper: [finger_joint1]`)
2. Write a Python modality config (`so100_config.py` is a working example for a 6-DOF arm)
3. Convert our LeRobot v3 data → v2 via their `convert_v3_to_v2.py` script
4. Run `launch_finetune.py --embodiment-tag NEW_EMBODIMENT --modality-config-path openarm_config.py`

The SO-100 example in the repo is a 6-DOF hobby arm — even smaller than our 7-DOF OpenArm. If they can fine-tune on that, we absolutely can.

### Hardware reality check

| Operation | Requirement | Our RTX 5080 (16.6 GB) |
|-----------|------------|------------------------|
| **Inference** | 16 GB+ VRAM | ✅ Just fits |
| **Fine-tuning** | 40 GB+ (recommended H100/L40) | ❌ Cannot fine-tune locally |

> [!IMPORTANT]
> **We can run inference locally but must fine-tune on cloud**. Options:
> - Rent H100 or L40 GPU on Lambda/RunPod (~$2/hr)
> - Use NVIDIA DGX Cloud
> - Use Google Colab Pro+ A100

### What changes in our plan

1. **Model swap**: GR00T N1.7 replaces SmolVLA as primary VLA model
   - SmolVLA becomes the **lightweight fallback** for when we need faster iteration
   - GR00T becomes the **production target** for best performance
   
2. **Data format**: Our `convert_to_lerobot.py` outputs v3. GR00T needs v2 + `modality.json`
   - Add a v3→v2 conversion step (script provided by NVIDIA)
   - Create `openarm_modality_config.py` mapping our joints
   
3. **Inference node**: GR00T uses a server-client (ZMQ) architecture vs. SmolVLA's in-process model
   - Our `vla_inference_node.py` needs to support both:
     - SmolVLA: in-process LeRobot policy
     - GR00T: ZMQ client connecting to `Gr00tPolicy` server
   
4. **Action space**: GR00T N1.7 prefers **relative EEF** (delta from current pose) rather than absolute joint positions
   - This is actually better for generalization
   - Our action executor needs to convert EEF deltas → joint commands (via IK)
   - This is where MoveIt/TRAC-IK comes in (already working from Phase 2!)

5. **Fine-tuning workflow**: collect data → convert → upload to cloud GPU → fine-tune → download checkpoint → deploy locally

### Compatibility with our VIC architecture

GR00T fits perfectly into our 3-tier CompliantVLA-adaptor architecture:
- **Tier 1 (VIC, 1000 Hz)**: Our `compliance_controller.cpp` — unchanged
- **Tier 2 (Impedance Coach, ~1 Hz)**: Can be a second GR00T head or separate VLM
- **Tier 3 (VLA, ~5-10 Hz)**: GR00T N1.7 replaces SmolVLA here

The server-client architecture actually makes Tier separation cleaner — the GR00T server runs independently, our ROS 2 nodes just query it via ZMQ.

---

## 3. GEAR-SONIC — Not Applicable

**What it is**: A humanoid behavior foundation model for **whole-body control** — walking, running, crawling, jumping, and manipulation using a full humanoid body (legs, torso, arms, hands). Trained on large-scale human motion capture data.

### Why it's completely irrelevant for us

1. **Wrong robot type**: SONIC is for bipedal humanoids (Unitree G1 specifically). OpenArm is a fixed-base 7-DOF bimanual arm system.

2. **Wrong control problem**: SONIC solves locomotion + balance + whole-body coordination. We have no legs, no torso, no balance problem.

3. **Wrong action space**: SONIC outputs full-body joint commands (30+ DOF including legs). Our system is 7 joints per arm.

4. **VR teleoperation**: Uses PICO VR headset for whole-body motion capture → humanoid control. Not applicable to tabletop manipulation.

The only tangential connection is that SONIC integrates with GR00T N1.7 as a low-level decoder — but that workflow is specific to humanoids (`UNITREE_G1_SONIC` embodiment tag).

**Verdict**: Completely skip. Zero relevance to OpenArm.

---

## Summary: Recommended Plan Changes

### Immediate (Phase 3 — current)
1. **Keep SmolVLA as Phase 3 baseline** — it's simpler and already set up
2. **Add GR00T N1.7 as Phase 3.5 upgrade target** — after SmolVLA baseline works
3. **Ensure data format compatibility** — our LeRobot v3 data must convert cleanly to GR00T v2

### Short-term (Phase 4)
1. **Create `openarm_modality_config.py`** for GR00T fine-tuning
2. **Add relative EEF action support** to action executor (needs IK bridge)
3. **Set up cloud fine-tuning workflow** (Lambda/RunPod H100)
4. **GR00T Policy Server ↔ ROS 2 ZMQ bridge** for inference

### Architecture Impact
Our 3-tier architecture remains valid — GR00T just drops into the Tier 3 slot where SmolVLA currently sits. No changes to Tier 1 (VIC) or Tier 2 (impedance coach).

### Model Strategy (revised)
```
Phase 3:  SmolVLA (fast iteration, validation of pipeline)
Phase 3.5: GR00T N1.7 (fine-tune on cloud, deploy locally)  ← NEW
Phase 4:  GR00T + VIC integration (impedance scheduling)
```
