# GR00T Joint Order Audit — End-to-End Pipeline Trace

## Conclusion

> [!IMPORTANT]
> **The joint ordering IS correct.** The data pipeline is consistent from training CSV through model output.
> The real issue is `--action-scale 3.0` amplifying the model's small predictions into dangerous overshooting.

---

## Full Pipeline Trace

### 1. Training CSV → Parquet (verified ✅)

| CSV Column | Joint | Frame 0 Value | Parquet Index | Parquet Value | Match |
|-----------|-------|---------------|---------------|---------------|-------|
| pos_0 | J1 | -0.0200 | state[0] | -0.0200 | ✅ |
| pos_1 | J2 | -0.0059 | state[1] | -0.0059 | ✅ |
| pos_2 | J3 | +0.0860 | state[2] | +0.0860 | ✅ |
| pos_3 | J4 | -0.0452 | state[3] | -0.0452 | ✅ |
| pos_4 | J5 | -0.0788 | state[4] | -0.0788 | ✅ |
| pos_5 | J6 | -0.0227 | state[5] | -0.0227 | ✅ |
| pos_6 | J7 | +0.1844 | state[6] | +0.1844 | ✅ |
| pos_7 | Grip | +0.0001 | state[7] | +0.0001 | ✅ |

### 2. Modality.json (verified ✅)

```json
state.single_arm: indices [0:7] → J1..J7
state.gripper:    indices [7:8] → Grip
action.single_arm: indices [0:7] → J1..J7  
action.gripper:    indices [7:8] → Grip
```

### 3. Inference Input (verified ✅)

```python
# gr00t_inference.py line 243-248
observation.state.single_arm = current_joints[:7]  # [J1..J7]
observation.state.gripper    = current_gripper      # Grip
```

### 4. Bridge Feedback → Inference (verified ✅)

```python
# vla_bridge_node.py line 101-120
# Reads joints BY NAME: openarm_right_joint1..7
# Sends: {"joints": [J1,J2,...,J7], "gripper": finger_pos}

# gr00t_inference.py line 324-326
# Receives: current_joints = fb["joints"][:7]  # [J1..J7]
```

### 5. Model Output → Bridge → Robot (verified ✅)

```python
# Model outputs: action["single_arm"][0] = [J1..J7] absolute positions
# Bridge receives via UDP and publishes to:
#   /right_joint_trajectory_controller/joint_trajectory
#   joint_names = [openarm_right_joint1..joint7]
```

## What's Actually Wrong

The joint ordering is **correct** throughout. The issues that caused the dangerous motion:

1. **`--action-scale 3.0`** amplified small model predictions into large jumps
2. The model (500 steps) produces correct **directions** but small **magnitudes**
3. 3× scaling converted those small-but-correct deltas into overshoots
4. The model's predictions are relative to current state — scaling the delta makes them overshoot the training distribution

## Recommendation

- Use `--action-scale 1.0` (no scaling) and let the model predict naturally
- If motion is too small, train for more steps (1000-2000) rather than artificially amplifying
- Use `--ema-alpha 0.5` for heavy smoothing during initial testing
