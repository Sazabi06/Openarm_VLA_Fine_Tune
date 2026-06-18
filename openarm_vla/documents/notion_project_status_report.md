# OpenArm VLA Stack — Technology Evaluation Report

**Date:** May 8, 2026
**Author:** Agent-O (Orchestrator)
**Status:** Approved by project lead

---

## Executive Summary

We evaluated three emerging technologies against our OpenArm bimanual manipulation project. **One is a clear win** that reshapes our VLA model strategy:

| Technology | Verdict | Impact |
|------------|---------|--------|
| **GR00T N1.7** (NVIDIA) | ✅ **Adopt** | Replaces SmolVLA as production VLA target. 3B-param foundation model, Apache 2.0, fits our GPU. |
| **TiPToP** (MIT) | 🟡 Monitor | Different paradigm (TAMP, not VLA). Its motion planner (cuRobo) is worth watching for later phases. |
| **GEAR-SONIC** (NVIDIA) | ❌ Skip | Humanoid locomotion controller. Not applicable to table-top arm manipulation. |

**Key decision:** Our model progression is now **SmolVLA → GR00T N1.7**, not SmolVLA → Pi 0.5.

---

## 1. GR00T N1.7 — New Production VLA Target

### What Is It

NVIDIA Isaac GR00T N1.7 is an open, cross-embodiment Vision-Language-Action (VLA) foundation model. It uses a Cosmos-Reason2-2B vision-language backbone with a diffusion transformer head to predict continuous robot actions from camera images and language instructions.

- **Model size:** 3B parameters
- **License:** Apache 2.0 (code + weights — fully commercial)
- **Pretraining:** 20,000 hours of human video (EgoScale) + diverse robot demonstrations
- **Repo:** [github.com/NVIDIA/Isaac-GR00T](https://github.com/NVIDIA/Isaac-GR00T) (7k stars)
- **Paper:** [arxiv.org/abs/2503.14734](https://arxiv.org/abs/2503.14734)

### Why We're Adopting It

| Capability | SmolVLA (Phase 3) | GR00T N1.7 (Phase 3.5) |
|------------|-------------------|------------------------|
| Parameters | 450M | 3B |
| VRAM (inference) | ~1.5 GB | ~16 GB ✅ fits RTX 5080 |
| Pretraining data | LeRobot datasets | 20K hrs human video + robot demos |
| Cross-embodiment | Limited | Explicit `NEW_EMBODIMENT` support |
| Action space | Absolute joint positions | Relative EEF deltas (better generalization) |
| Action chunking | Variable | 16-step diffusion denoising |
| Data format | LeRobot v3 | LeRobot v2 + modality.json (converter provided) |
| Inference architecture | In-process Python | Server-client ZMQ (cleaner separation) |
| TensorRT acceleration | ❌ | ✅ Full ONNX → TRT export |
| License | Apache 2.0 | Apache 2.0 |

### Fine-Tuning for OpenArm

GR00T has a working example for the SO-100, a 6-DOF hobby arm. Our 7-DOF OpenArm is a more capable platform — fine-tuning should be straightforward.

**What we need to create:**
1. `openarm_modality_config.py` — maps our 7 arm joints + gripper to GR00T's state/action schema
2. `modality.json` — describes our camera keys and joint dimensions
3. LeRobot v3 → v2 conversion step (NVIDIA provides `convert_v3_to_v2.py`)

**Hardware requirement:**
- **Inference:** RTX 5080 (16GB) ✅ runs locally
- **Fine-tuning:** H100 or L40 (40GB+) — cloud GPU required (~$2/hr on Lambda/RunPod)

### Architecture Fit

GR00T drops directly into our validated 3-tier control architecture:

```
┌─────────────────────────────────────────────────┐
│ Tier 3: VLA Policy (~5-10 Hz)                   │
│ ┌───────────┐    ┌──────────────┐               │
│ │ SmolVLA   │ OR │ GR00T N1.7   │               │
│ │ (Phase 3) │    │ (Phase 3.5+) │               │
│ └─────┬─────┘    └──────┬───────┘               │
│       │    action targets│                       │
│       ▼                  ▼                       │
│ ┌─────────────────────────────────┐              │
│ │ Action Executor (EEF→Joint IK) │              │
│ └──────────────┬──────────────────┘              │
├────────────────┼────────────────────────────────┤
│ Tier 2: Impedance Coach (~1 Hz)                  │
│ ┌──────────────┴──────────────────┐              │
│ │ impedance_profile_manager.py    │              │
│ │ (semantic impedance scheduling) │              │
│ └──────────────┬──────────────────┘              │
├────────────────┼────────────────────────────────┤
│ Tier 1: VIC Safety Layer (1000 Hz)               │
│ ┌──────────────┴──────────────────┐              │
│ │ compliance_controller.cpp       │              │
│ │ (real-time force/impedance)     │              │
│ └─────────────────────────────────┘              │
└─────────────────────────────────────────────────┘
```

GR00T's ZMQ server-client architecture makes tier separation even cleaner — the policy server runs independently on GPU while ROS 2 nodes query it asynchronously.

---

## 2. TiPToP — Watch List (cuRobo)

### What Is It

TiPToP (MIT, 2026) is a modular Task and Motion Planning (TAMP) system that performs multi-step manipulation from RGB images and natural language — **with zero training and zero demonstrations**. It combines:
- Gemini VLM for object detection and task parsing
- FoundationStereo for 3D depth
- M2T2 for grasp detection
- SAM2 for segmentation
- cuRobo/cuTAMP for GPU-accelerated collision-free motion planning

**Key claim:** Matches or outperforms π₀.₅-DROID (350 hrs of training data) on 28 tasks with literally zero robot data.

- **Paper:** [arxiv.org/abs/2603.09971](https://arxiv.org/abs/2603.09971)
- **Docs:** [tiptop-robot.readthedocs.io](https://tiptop-robot.readthedocs.io)

### Why We're NOT Adopting It (Now)

| Issue | Details |
|-------|---------|
| Wrong paradigm | Classical TAMP (plan + execute), not learned VLA. We're building a VLA system. |
| Hardware lock-in | Built for Franka + Robotiq + DROID stereo. Porting to OpenArm requires new robot client, collision spheres, camera calibration. |
| Limited task scope | Pick-and-place only. No stacking, no in-hand manipulation, no contact-rich tasks. |
| Non-commercial deps | cuRobo, cuTAMP, M2T2, FoundationStereo all under NVIDIA Source Code License (research only). |
| Single-arm only | No bimanual support. |

### Why We're Keeping It on Radar

**cuRobo** — NVIDIA's GPU-accelerated motion planning library — is genuinely impressive. If MoveIt Servo proves too slow for Phase 4 real-time Cartesian tracking, cuRobo could be the replacement. It provides:
- GPU-parallel IK solving
- Collision-free trajectory generation
- Sub-millisecond planning times

We note this as a Phase 4+ option.

---

## 3. GEAR-SONIC — Not Applicable

SONIC is a humanoid whole-body control model for bipedal locomotion (walking, running, crawling). It's designed for robots like the Unitree G1 humanoid — legs, torso, balance, and coordination.

**OpenArm is a fixed-base tabletop arm system.** SONIC has zero relevance to our project. Skipped.

---

## Updated Roadmap

```
Phase 2  ✅ COMPLETE (visual reaching, impedance, gripper)
   │
Phase 3  ◀── CURRENT
   │     SmolVLA baseline + drag-to-teach data collection
   │     Pipeline validation: record → convert → train → infer
   │
Phase 3.5  ← NEW
   │     GR00T N1.7 integration
   │     - Create openarm_modality_config.py
   │     - Convert data v3 → v2
   │     - Fine-tune on cloud GPU (H100)
   │     - Deploy locally (RTX 5080)
   │     - ZMQ server-client inference node
   │
Phase 4  VLA + VIC integration
   │     - Impedance scheduler (CompliantVLA-adaptor paper)
   │     - Force-aware manipulation
   │     - Relative EEF → joint IK bridge
   │     - (Optional) cuRobo if MoveIt insufficient
   │
Phase 5  Production deployment
         - TensorRT optimization for GR00T
         - Full bimanual VLA control
```

---

## Key References

| Reference | Type | Relevance |
|-----------|------|-----------|
| [GR00T N1.7](https://github.com/NVIDIA/Isaac-GR00T) | VLA Model | Production VLA target (Phase 3.5) |
| [GR00T N1.7-3B weights](https://huggingface.co/nvidia/GR00T-N1.7-3B) | Model Checkpoint | Base model for fine-tuning |
| [GR00T fine-tune guide](https://github.com/NVIDIA/Isaac-GR00T/blob/main/getting_started/finetune_new_embodiment.md) | Tutorial | How to add OpenArm as NEW_EMBODIMENT |
| [CompliantVLA-adaptor](https://arxiv.org/abs/2601.15541) | Paper | Validates our 3-tier VIC+VLA architecture |
| [SmolVLA](https://huggingface.co/lerobot/smolvla_base) | VLA Model | Phase 3 baseline (lightweight) |
| [LeRobot](https://github.com/huggingface/lerobot) | Framework | Data format and training toolchain |
| [TiPToP](https://tiptop-robot.readthedocs.io) | TAMP System | Monitor for cuRobo motion planning |
| [cuRobo](https://github.com/NVlabs/curobo) | Motion Planner | Phase 4+ alternative to MoveIt |

---

## Decision Log

| Date | Decision | Rationale |
|------|----------|-----------|
| 2026-04-15 | Multi-agent architecture (C1/C2/R/O) | Separate controls and vision concerns |
| 2026-04-29 | Impedance control as safety layer | VLA-only fails in contact-rich tasks |
| 2026-05-01 | TRAC-IK Manipulation1 solver | Reduce twisted arm configurations |
| 2026-05-04 | SmolVLA as starting model | Lightweight, fits GPU, fast iteration |
| 2026-05-04 | CompliantVLA-adaptor 3-tier architecture | Validated by paper (arXiv:2601.15541) |
| 2026-05-08 | **GR00T N1.7 as production VLA target** | 3B params, Apache 2.0, cross-embodiment, LeRobot-native |
| 2026-05-08 | cuRobo on watch list | GPU motion planning, Phase 4+ fallback |
| 2026-05-08 | GEAR-SONIC rejected | Humanoid-only, not applicable |
