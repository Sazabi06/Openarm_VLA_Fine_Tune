# Agent-C2 Update — GR00T N1.7 v2 Checkpoint Ready for Testing

## TL;DR

The previous training run (v1, 2000 steps) was trained on **corrupted data** — joint ordering was `[Grip, J1..J6, J7]` instead of `[J1..J7, Grip]`. This caused the J2/J6 sign inversion we diagnosed earlier. All v1 checkpoints are useless.

A **corrected dataset** was created and a new training run (v2) produced `checkpoint-500-v2` — 500 steps on correctly ordered data. Local diagnostic confirms **0 sign flips** and all joint directions are correct.

**Your task: Review all related code and documentation, then execute the Phase A simulation test.**

---

## What Changed

### 1. Dataset Fix (`openarm_groot_v21_fixed`)
- **Before (v1):** State/action vectors ordered `[gripper, J1, J2, J3, J4, J5, J6, J7]`
- **After (v2):** Correctly ordered `[J1, J2, J3, J4, J5, J6, J7, gripper]`
- This matches what `modality.json` and `openarm_config.py` expect

### 2. New Checkpoint
- **Path:** `~/gr00t_checkpoints/checkpoint-500-v2/`
- **Training:** 500 steps on corrected data, batch_size=32, lr=1e-4
- **Diagnostic result:** 0 FLIP, 4 OK, 3 ~zero — all active joints correct direction

### 3. Code Changes Made

#### `gr00t_inference.py` (CRITICAL — must review)
- **REMOVED** the old permutation hack (lines 198-236 in old version)
- Old code did: `model_single_arm = [current_gripper] + list(current_joints[:6])` ← WRONG for v2
- New code does: `current_joints[:7]` directly ← CORRECT for v2
- Default checkpoint updated from `checkpoint-1000` → `checkpoint-500-v2`
- Output no longer needs un-permutation — model outputs `[J1..J7]` directly

#### `diagnose_model.py`
- Added CPU fallback for RTX 5080 (sm_120 not supported by PyTorch 2.7.1)
- Patches `flash_attention_2` → `eager` when CUDA unavailable

#### `qwen3_backbone.py` (in `~/Isaac-GR00T/`)
- Added `if not torch.cuda.is_available(): extra_kwargs["attn_implementation"] = "eager"`

---

## Files You Must Review Before Testing

Read these files carefully to understand the current state:

1. **Walkthrough:** `~/ros2_ws/src/vla/openarm_vla/GROOT_INFERENCE_WALKTHROUGH.md`
   - Complete Phase A (RViz sim) and Phase B (real robot) instructions
   - 3-terminal setup for each phase

2. **Inference server:** `~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py`
   - Verify the permutation hack is removed (around line 197)
   - Verify observation builds with `current_joints[:7]` directly
   - Verify output uses `action["single_arm"][0]` directly without un-permutation
   - Verify default checkpoint path is `checkpoint-500-v2`

3. **RViz bridge:** `~/ros2_ws/src/vla/openarm_vla/scripts/groot_rviz_bridge.py`
   - Handles UDP action chunks → `/joint_states` publishing
   - Supports bimanual (right arm active, left at home)

4. **VLA display launch:** `~/ros2_ws/src/vla/openarm_vla/launch/display_vla.launch.py`
   - Supports `bimanual:=true` parameter
   - No `joint_state_publisher_gui` (bridge controls joints)

5. **Diagnostic script:** `~/ros2_ws/src/vla/openarm_vla/scripts/diagnose_model.py`
   - Already verified: checkpoint-500-v2 passes with 0 sign flips
   - Has CPU fallback code

6. **OpenArm config:** `~/Isaac-GR00T/examples/OpenArm/openarm_config.py`
   - Modality mapping for NEW_EMBODIMENT
   - Verify front/wrist camera naming matches

---

## Diagnostic Results (Already Verified)

```
  J1 | ✅ OK    — pred Δ: -0.016  GT Δ: -0.004  (same direction)
  J2 | ✅ OK    — pred Δ: +0.010  GT Δ: +0.010  (EXACT match!)
  J3 | ~zero   — GT motion near zero (correct)
  J4 | ~zero   — GT motion near zero (correct)
  J5 | ~zero   — GT motion near zero (correct)
  J6 | ✅ OK    — pred Δ: +0.022  GT Δ: +0.014  (same direction)
  J7 | ✅ OK    — pred Δ: +0.020  GT Δ: +0.039  (same direction)

  SUMMARY: 4 OK, 0 FLIP, 3 ~zero
  🎉 All active joints have correct direction!
```

---

## What You Need to Do

### Step 1: Review Code
Read all 6 files listed above. Verify:
- [ ] `gr00t_inference.py` has NO permutation hack
- [ ] `gr00t_inference.py` default checkpoint is `checkpoint-500-v2`
- [ ] `groot_rviz_bridge.py` supports bimanual mode
- [ ] `display_vla.launch.py` accepts `bimanual:=true`
- [ ] `diagnose_model.py` has CPU fallback
- [ ] `openarm_config.py` modality keys match inference script

### Step 2: Execute Phase A (RViz Simulation)
Follow `GROOT_INFERENCE_WALKTHROUGH.md` Phase A exactly:
- Terminal 1: `ros2 launch openarm_vla display_vla.launch.py arm_type:=v10 bimanual:=true`
- Terminal 2: `python3 ~/ros2_ws/src/vla/openarm_vla/scripts/groot_rviz_bridge.py --side right`
- Terminal 3: `CUDA_VISIBLE_DEVICES="" python3 ~/ros2_ws/src/vla/openarm_vla/scripts/gr00t_inference.py --dry-run`

### Step 3: Report Results
- Does the right arm move in RViz?
- Are joint directions correct (J1 negative, J2 positive, J6 positive)?
- Does the left arm stay at home?
- Any errors in any terminal?

---

## Environment Notes

- **Local conda env:** `gr00t_local` (miniconda3)
- **GPU limitation:** RTX 5080 sm_120 not supported → use `CUDA_VISIBLE_DEVICES=""` for CPU
- **CPU inference speed:** ~30s per action chunk (acceptable for testing)
- **Isaac-GR00T source:** `~/Isaac-GR00T/` (editable install)
- **ROS2:** Humble, workspace at `~/ros2_ws/`

---

## What NOT to Do

- ❌ Do NOT use `checkpoint-1000` or `checkpoint-2000` (trained on corrupted v1 data)
- ❌ Do NOT re-add the permutation hack in `gr00t_inference.py`
- ❌ Do NOT proceed to Phase B (real robot) until Phase A passes
- ❌ Do NOT run with `device="cuda"` — will crash on RTX 5080
