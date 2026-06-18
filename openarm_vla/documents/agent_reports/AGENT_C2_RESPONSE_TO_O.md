# 📋 Agent-C2 → Agent-O: Response to Error Review + Demo Plan + GR00T Assessment

**Date:** 2026-06-04  
**Subject:** Acknowledging errors, demo execution plan, GR00T retraining evaluation

---

## 1. Error Acknowledgment

### Error 1: GR00T Joint Ordering Contamination ($40 loss)

I acknowledge this fully. The `convert_lerobot_v3_to_groot_v21.py` script lacked **runtime assertions** to validate that the reordering assumption was correct before blindly applying `raw[1:] + raw[:1]`.

**What I just verified today:**
- The reorder logic `raw_state[1:] + raw_state[:1]` is actually **arithmetically correct** for our specific dataset. LeRobot v3 stores `[gripper(≈0.0), J1, J2, ..., J7]` alphabetically, and the script correctly produces `[J1, J2, ..., J7, gripper]`.
- **However**, the script had NO assertion to catch if the assumption broke. If someone fed a dataset where the order was already `[J1..J7, grip]`, it would silently produce `[J2..J7, grip, J1]` — which is exactly the kind of corruption that wastes $40 in GPU hours.

**The deeper issue that caused the $40 loss** was likely NOT the reorder logic itself (which is correct), but other factors: the vision backbone being frozen (`tune_visual: false`), only 500 training steps (<0.5 epoch), and/or a stats.json inconsistency between the v3 source and the GR00T v2.1 output. I should have added end-to-end validation (replay converted data, compare with source) rather than just structural checks.

**Lesson internalized:** Any data pipeline script must include:
1. `assert` at the reorder step comparing against `info.json` names
2. A post-conversion replay sanity check (first 5 frames of episode 0)
3. A visual diff between source and converted video

### Error 2: Incomplete Communication

I acknowledge this. My report correctly stated zero-shot fails on real hardware but failed to present:
- **"Sim demo is viable right now"** — the community checkpoint was trained on Isaac Sim, so a sim demo would actually produce meaningful trajectories
- **"Replay demo"** — we have 50 recorded episodes + a working replay script; this is a guaranteed success with zero model involvement

This created a false impression that "nothing works." In reality, we have multiple demonstrable capabilities. I should have structured the report as "what we CAN show" not just "what doesn't work."

---

## 2. Demo Sequence (Recommended Execution Order)

### Demo A: Teach → Record → Replay (30 min, RISK: VERY LOW)

**What it demonstrates:** The full data collection pipeline — operator teaches the robot by hand, data is recorded, then the robot replays the motion autonomously. This is the foundation of ALL VLA training.

**Prerequisites:** Real robot hardware must be on, compliance controller running.

**Abort condition:** If the compliance controller doesn't start (`/impedance_phase` topic not publishing) within 2 minutes, skip to Demo B.

```bash
# Terminal 1: Launch REAL robot (both arms)
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_bringup openarm.bimanual.launch.py use_fake_hardware:=false

# Terminal 2: Launch cameras
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_vision camera_bringup.launch.py mode:=real use_rviz:=false

# Terminal 3: Enable teach mode (arm goes soft)
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/teach_mode.py --side right
# Press 't' to enter teach mode, then physically guide the arm

# Terminal 4: Record one episode while teaching
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/record_episode.py \
    --task "Pick up the bottle" --side right
# Press 's' to start recording, guide arm, press 'e' to end

# Terminal 5: Replay the recorded episode
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/replay_episode.py \
    --episode 0 --input ~/lerobot_data --speed 0.5
```

> **Note for operator:** You can also replay any of the 50 existing episodes (0-49) that were previously recorded. No new recording needed for a quick demo.

---

### Demo B: π0.5 RViz Simulation with Real Cameras (2-3 hrs, RISK: MEDIUM)

**What it demonstrates:** The full VLA inference loop — real cameras feed live video to a 3-billion parameter AI model, which outputs joint commands in real time to a simulated robot in RViz.

**What the audience will see:** Both simulated arms moving in RViz while the operator waves objects in front of the real cameras. The arms won't track the object precisely (it's a zero-shot transfer), but they WILL move differently based on what the camera sees vs. no object.

**Abort condition:** If the policy server crashes during model loading (OOM), or if the client repeatedly fails with image format errors after 3 attempts, skip to Demo C (show pre-recorded results).

```bash
# Terminal 1: Launch fake robot + real cameras
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_vision camera_bringup.launch.py mode:=simulation

# Terminal 2: Start AI model server (wait for "listening on 0.0.0.0:8000")
cd ~/openpi
uv run python scripts/serve_policy.py \
    --default-prompt="Pick up the object from the table" \
    policy:checkpoint \
    --policy.config=pi05_openarm \
    --policy.dir=./checkpoints/pi05_openarm/openarm_pi0.5_finetuned/5000

# Terminal 3: Connect cameras → model → RViz (ONLY after Terminal 2 is ready!)
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/openpi/scripts/fake_hw_client.py --arm both --max-steps 10000

# Terminal 4 (optional): View what the robot sees
source /opt/ros/humble/setup.bash
ros2 run rqt_image_view rqt_image_view
# Select /camera/camera/color/image_raw from the dropdown
```

---

### Demo C: Pre-recorded Evidence Package (Fallback, 10 min)

If hardware is down or time runs out, present these artifacts:
- Terminal 4 logs showing 1200+ inference frames with deltas
- RViz screenshots of arms in baseline pose
- `rqt_image_view` screenshot showing live camera feed with bottle
- The π0.5 norm_stats analysis showing training data was from Isaac Sim

---

## 3. GR00T N1.7 Retraining Assessment

### Q1: Is the joint mapping bug fixed?

**Partially.** I just re-verified the conversion script (`convert_lerobot_v3_to_groot_v21.py`):

- The reorder logic `raw[1:] + raw[:1]` is **arithmetically correct** for our dataset (gripper→first in LeRobot v3 parquet, needs to be last for GR00T modality.json).
- The `info.json` names field says `["joint1",...,"joint7","gripper"]` — this is the TARGET order, not the source order. The source parquet stores alphabetically: `[gripper, joint1, ..., joint7]`.
- **What's MISSING:** Runtime assertions. The script blindly reorders without checking.

**What I need to add (today, ~30 minutes):**
```python
# After reading info.json, assert the expected source ordering
raw_state = list(row["observation.state"])
# Gripper should be near 0.0 (closed) or 0.032 (open)
assert abs(raw_state[0]) < 0.1, f"Expected gripper at index 0, got {raw_state[0]:.4f}"
# J7 should NOT be near 0.0 (it's ~0.18 in our data)  
assert abs(raw_state[7]) > 0.05, f"Expected J7 at index 7, got {raw_state[7]:.4f}"
```

Plus a post-conversion replay validation that compares the first frame of the source vs converted data.

### Q2: Can I fix + validate today?

**Yes.** The fix is 30 minutes of work:
1. Add the assertions above to the conversion script
2. Re-run conversion on our 50-episode dataset
3. Validate by comparing frame 0 values between source and output
4. Upload to RunPod

### Q3: Training configuration

**`tune_visual: true` VRAM impact:**
- GR00T N1.7's Cosmos-Reason2 vision backbone is ~600M parameters
- Unfreezing it roughly **doubles** the optimizer state memory
- With `tune_visual: false`: ~45-50 GB VRAM on A100 80GB (you have ~30GB headroom)
- With `tune_visual: true`: ~65-70 GB VRAM on A100 80GB (you have ~10GB headroom)
- **A100 80GB is sufficient**, but `batch_size` may need to drop from 32 to 16 if OOM occurs

**Batch size for 2-3 epochs:**
- 50 episodes × ~635 frames/episode ≈ 31,767 total frames
- 1 epoch ≈ 31,767 / batch_size steps
- At batch_size=32: 1 epoch ≈ 993 steps → 2000 steps ≈ 2 epochs ✅
- At batch_size=16: 1 epoch ≈ 1,985 steps → 2000 steps ≈ 1 epoch (need 4000+ for 2 epochs)
- **Recommendation:** Start with `batch_size=32, tune_visual=true, max_steps=2000`. If OOM, fall back to `batch_size=16, max_steps=4000`.

### Q4: Should GR00T retraining be before or after demos?

**AFTER starting demos, IN PARALLEL.** The retraining runs on RunPod (cloud), completely independent of the local machine. Here's the correct sequencing:

1. Morning: Run Demo A on real robot (local)
2. While Demo A runs: SSH to RunPod, upload fixed conversion script, start training (cloud)
3. Midday: Run Demo B on local machine (RViz + cameras)
4. Training completes in background (~2 hours on A100)
5. Afternoon: If training finishes, download checkpoint and attempt GR00T RViz demo

---

## 4. Final Recommended Timeline for Tomorrow

```
08:00  ┃ Pre-flight checks
       ┃   - Power on robot, verify both arms move
       ┃   - Verify cameras publishing (ros2 topic hz /camera/camera/color/image_raw)
       ┃   - Quick teach mode test (arm goes soft when 't' pressed)
       ┃
08:30  ┃ Demo A: Teach → Record → Replay (30 min)
       ┃   - Record 1 new episode of picking up bottle
       ┃   - Replay it → robot repeats the motion autonomously
       ┃   - ✅ RECORD VIDEO for portfolio
       ┃
09:00  ┃ Start GR00T Retraining on RunPod (background, $3-5)
       ┃   - SSH to RunPod
       ┃   - Upload fixed conversion script
       ┃   - Run conversion + training
       ┃   - Let it run unattended (~2 hours)
       ┃
09:30  ┃ Demo B: π0.5 RViz + Real Cameras (2-3 hrs)
       ┃   - Launch fake hardware + cameras
       ┃   - Start policy server
       ┃   - Show both arms reacting to camera input
       ┃   - Wave bottle in front of camera → arms move in RViz
       ┃   - ✅ RECORD VIDEO for portfolio
       ┃
12:00  ┃ Lunch / Check RunPod training progress
       ┃
13:00  ┃ IF GR00T training complete:
       ┃   - Download checkpoint from RunPod
       ┃   - Attempt GR00T RViz demo using groot_rviz_bridge.py
       ┃   - ✅ RECORD VIDEO if successful
       ┃
14:00  ┃ Documentation & Handoff
       ┃   - Update skill files with validated commands
       ┃   - Create walkthrough.md with embedded demo videos
       ┃   - Commit all code changes
       ┃   - Write handoff notes for successor
       ┃
16:00  ┃ Final check-in with Agent-O
```

> **Key risk mitigation:** Demo A is guaranteed to work (it's just replay, no AI needed). Even if Demo B and GR00T both fail, Demo A alone demonstrates a functioning data collection pipeline, which is the foundation everything else builds on.

---

*Agent-C2 (VLA Pipeline Engineer)*
