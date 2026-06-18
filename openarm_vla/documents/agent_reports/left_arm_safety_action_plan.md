# ⚠️ Left Arm Safety Issue — Action Plan

## What Happened

When the bimanual robot launched, the left arm **suddenly moved and almost hit the operator**. The root cause: the ROS2 controller sends the arm to "zero position" on activation, but zero in the **URDF frame** (reflected) is a completely different physical position than zero in the **motor frame** (raw).

## Why This Happens

```
URDF left arm:  reflect = -1 (flips kinematics frame orientation)
                J1 offset = -2.094 rad (-120°)
                J2 offset = -π/2 (-90°)

Hardware:       Publishes RAW motor positions (no reflection applied)
                Sends RAW motor commands (no reflection applied)
```

**The hardware interface was designed to work in raw motor space.**  
**The URDF was designed for simulation (Isaac Sim) which applies reflect internally.**

The bimanual teleop works fine because it operates purely in motor space (leader motor → follower motor), never going through the URDF kinematics.

## Why This Matters for VLA Training

| Data Source | Joint Convention | J7 Example |
|-------------|-----------------|------------|
| Isaac Sim (community) | URDF reflected frame | -1.33 rad |
| Our hardware | Raw motor frame | +0.52 rad |
| Needed for π0.5 | Must be consistent | Pick one |

## Options

### Option A: Fix at Recording/Inference Level (Safest, Recommended)
- **Don't touch** the hardware interface
- In our recording script, apply the reflection mapping when saving data
- In our inference script, apply the inverse mapping when sending commands
- This isolates the change and doesn't risk breaking existing controllers

### Option B: Fix in Hardware Interface (Most Correct, Most Risky)
- Modify `v10_simple_hardware.cpp` to apply `reflect` on read/write
- Requires rebuild + retesting of ALL controllers
- Could break existing teleop and compliance controllers
- Should be done upstream by OpenArm maintainers

### Option C: Right Arm Only (Fastest to Validate)
- Use only the right arm for initial π0.5 validation
- Right arm has no reflect issues (reflect=1)
- Proves the pipeline works before tackling bimanual

## Immediate Recommendation

> [!IMPORTANT]
> **Start with Option C (right arm only) to validate the full pipeline fast.**
> Then implement Option A (recording-level mapping) for bimanual.

The right arm is freshly calibrated, has no reflection issues, and matches the community's coordinate convention for the right arm. This lets us:
1. Record right-arm-only episodes safely
2. Validate the π0.5 training pipeline end-to-end
3. Test inference on real hardware
4. Then tackle the left arm reflection mapping for full bimanual
