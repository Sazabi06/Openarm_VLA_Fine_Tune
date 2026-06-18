# Training Data Recording Guide

> Step-by-step guide for recording high-quality kinesthetic demonstration episodes
> for VLA fine-tuning on the OpenArm bimanual system.

---

## Terminal Map

| Terminal | Environment | Purpose |
|----------|-------------|---------|
| 1 | ROS 2 | CAN + Bringup + Cameras |
| 2 | ROS 2 | Compliance controllers (both arms) |
| 3 | ROS 2 | Impedance profile manager |
| 4 | ROS 2 | Teach mode, record, replay, home commands |
| 5 | conda lerobot | Conversion to LeRobot format |

---

## Step 1: Start the System

### Terminal 1 — CAN + ROS 2 + Cameras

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

### Terminal 2 — Compliance Controllers (both arms)

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 launch openarm_compliance_controller compliance.launch.py side:=right &
sleep 2
ros2 launch openarm_compliance_controller compliance.launch.py side:=left
```

Wait for: both `right` and `left` compliance controllers activated.

### Terminal 3 — Impedance Profile Manager

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/impedance_profile_manager.py \
  --ros-args -p side:=right
```

### Terminal 4 — Verify cameras (optional)

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/camera_viewer.py
```

Press `q` to close after verifying both HEAD and R_WRIST cameras show images.

---

## Step 2: Enter Teach Mode

### Terminal 4

```bash
source /opt/ros/humble/setup.bash && source ~/ros2_ws/install/setup.bash
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "teach"}'
```

The right arm should now feel weightless. Verify by gently pushing it by hand.

---

## Step 3: Record Episodes

### Terminal 4

```bash
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/record_episode.py \
  --task "Pick up the bottle" --side right
```

**Controls:**
- `s` — Start recording
- `e` — End episode (save)
- `d` — Discard current episode (bad attempt)
- `q` — Quit recorder

---

## Recording Best Practices

### What Makes a Good Episode

Each episode should be a **complete task from start to finish**:

1. **Start at home** — arm relaxed near home position, gripper open
2. **Reach** — move hand toward the target object
3. **Pre-grasp align** — position fingers around the object
4. **Grasp** — close gripper on the object
5. **Lift** — raise the object clearly off the table
6. **Hold briefly** — pause 1-2 seconds (confirms success)
7. **Place back** — set it down gently
8. **Release** — open gripper
9. **Retract** — pull hand back slightly

> [!IMPORTANT]
> **You do NOT need to return to home position during recording.**
> Stop recording (press `e`) after releasing the object. The VLA learns
> the task, not the reset motion. Use the home command between episodes.

### Quality Checklist

| Factor | ✅ Good | ❌ Bad |
|--------|---------|--------|
| **Speed** | Smooth, natural pace (15-30s total) | Too fast/jerky or too slow (>45s) |
| **Object position** | Vary position each episode (5-6 spots) | Same exact spot every time |
| **Approach angle** | Vary approach direction | Always identical path |
| **Grasp quality** | Firm grasp, clean lift | Fumbling, dropping, re-grasping |
| **Duration** | 15-30 seconds per episode | >45s means wasted frames |
| **Task completion** | Always complete the full task | Incomplete or failed episodes |
| **Motion smoothness** | Fluid, continuous movement | Hesitant, stop-and-go |

### Maximizing Data Quality

> [!TIP]
> **Variation is more important than quantity.**
> 50 diverse episodes beat 200 identical ones.

1. **Move the object** to 5-6 different positions on the table between episodes
2. **Rotate the object** — different orientations force the model to generalize
3. **Vary your approach** — reach from different angles (left, right, center)
4. **Vary grasp height** — sometimes grip high, sometimes low on the bottle
5. **Consistent lighting** — avoid changing lighting mid-session
6. **Discard failures** — press `d` if you drop the object or fumble. Only save clean episodes
7. **Keep natural pace** — don't overthink; move as you naturally would

### What the Model Learns

The VLA sees at each timestep:

| Input | Source | What it tells the model |
|-------|--------|------------------------|
| Head camera image | D435i | Where the object is on the table |
| Wrist camera image | D405 | Fine details during approach and grasp |
| Joint positions (7) | Joint state | Where the arm currently is |
| Gripper position (1) | Joint state | Open vs closed |

From these inputs, it predicts **the next action** (joint position targets + gripper).

---

## Step 4: Between Episodes

After pressing `e` to save an episode, reposition before starting the next:

### Send arm to home position (Terminal 4)

```bash
ros2 topic pub -1 /right_joint_trajectory_controller/joint_trajectory trajectory_msgs/msg/JointTrajectory "{joint_names: [openarm_right_joint1, openarm_right_joint2, openarm_right_joint3, openarm_right_joint4, openarm_right_joint5, openarm_right_joint6, openarm_right_joint7], points: [{positions: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], time_from_start: {sec: 3}}]}"
```

### Re-enter teach mode (Terminal 4)

```bash
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "teach"}'
```

### Move the bottle to a new position, then press `s` to start the next episode

> [!WARNING]
> After switching from transit to teach mode, the gripper may spring open
> (the position target resets to 0.0 = open). This is normal behavior.

---

## Step 5: Verify Recorded Data

After recording all episodes:

### Terminal 4

```bash
# List all episodes
ls ~/lerobot_data/

# Check a specific episode
cat ~/lerobot_data/episode_0000/metadata.json

# Verify frame counts
for d in ~/lerobot_data/episode_*/; do
  ep=$(basename $d)
  head=$(ls "$d/head_cam/" 2>/dev/null | wc -l)
  wrist=$(ls "$d/wrist_cam/" 2>/dev/null | wc -l)
  echo "$ep: head=$head wrist=$wrist"
done
```

**Good data**: Every episode has matching head_cam and wrist_cam frame counts.

---

## Step 6: Convert to LeRobot Format

### Terminal 5 (conda lerobot env)

```bash
export PATH="$HOME/miniforge3/bin:$PATH"
eval "$(conda shell.bash hook)"
conda activate lerobot

rm -rf ~/lerobot_dataset

python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/convert_to_lerobot.py \
  --input ~/lerobot_data \
  --output ~/lerobot_dataset \
  --repo-id local/openarm_bottle_pickup
```

### Verify conversion

```bash
find ~/lerobot_dataset -type f | sort
cat ~/lerobot_dataset/meta/info.json | python3 -m json.tool | head -20
```

Expected: `data/train-00000-of-00001.parquet` + 3 metadata files.

---

## Step 7: Replay to Verify (Optional)

### Terminal 4

```bash
# Exit teach mode first
ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "transit"}'

# Replay a specific episode (change number as needed)
python3 ~/ros2_ws/src/impedance_control/openarm_compliance_controller/scripts/replay_episode.py \
  --episode 0 --side right

# Return to home after replay
ros2 topic pub -1 /right_joint_trajectory_controller/joint_trajectory trajectory_msgs/msg/JointTrajectory "{joint_names: [openarm_right_joint1, openarm_right_joint2, openarm_right_joint3, openarm_right_joint4, openarm_right_joint5, openarm_right_joint6, openarm_right_joint7], points: [{positions: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], time_from_start: {sec: 3}}]}"
```

---

## Shutdown Procedure

1. Press `q` in the recorder (Terminal 4)
2. Exit teach mode: `ros2 topic pub -1 /impedance_phase std_msgs/msg/String '{data: "transit"}'`
3. Ctrl+C impedance profile manager (Terminal 3)
4. Ctrl+C compliance controllers (Terminal 2)
5. Ctrl+C bringup (Terminal 1)

---

## Session Targets

| Session | Episodes | Focus |
|---------|----------|-------|
| Session 1 | 10 episodes | Bottle center of table, various angles |
| Session 2 | 10 episodes | Bottle left side of table |
| Session 3 | 10 episodes | Bottle right side of table |
| Session 4 | 10 episodes | Bottle near edge of table |
| Session 5 | 10 episodes | Mixed positions, natural variation |
| **Total** | **50 episodes** | **Ready for SmolVLA fine-tuning** |

> [!TIP]
> Take breaks between sessions to avoid fatigue — tired demonstrations
> produce lower quality data (jerky, inconsistent movements).
