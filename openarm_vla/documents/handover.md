# OpenArm MoveItPy Stress Test — Handover Document

**Date:** 2026-04-01  
**Environment:** Ubuntu 22.04, ROS 2 Humble, MoveIt 2 (source build at `~/ros2_ws/src/moveit2`)

---

## 1. What Was Done

We debugged and fixed the OpenArm MoveItPy stress test system (`openarm_moveit_stress`) to resolve runtime crashes preventing autonomous pick-and-place cycles. The system uses a Python FSM orchestrator that calls MoveItPy for motion planning and execution.

### Fixes Applied (8 issues resolved)

| # | Issue | File(s) Modified | Fix |
|---|-------|-------------------|-----|
| A | `_get_current_pose()` used `base_link` frame which doesn't exist in URDF | `stress_test_orchestrator.py` | Changed `frame_id` to `"world"` (the URDF root) |
| B | `compute_cartesian_path` not exposed in MoveItPy Python API | `parabolic_trajectory.py` | Rewrote to multi-segment `set_goal_state()` + `plan()` calls |
| C | `execute()` called with wrong signature | `stress_test_orchestrator.py` | Changed to `self.moveit.execute("left_arm", traj, blocking=True)` |
| D | `set_goal_state()` used wrong kwarg `pose_stamped=` | `stress_test_orchestrator.py` | Changed to `pose_stamped_msg=` |
| E | Camera TF and VLA poses used non-existent `base_link` frame | `camera_tf_publisher.py`, `vla_pose_bridge.py` | Changed all `base_link` → `world` |
| F | Collision objects used `base_link` frame | `collision_scene_manager.py` | Changed to `world`; removed desk/pillar (conflict with home pose in sim) |
| G | `stress_test.launch.py` spawned its own `joint_state_publisher` + `robot_state_publisher`, conflicting with fake hardware bringup | `stress_test.launch.py` | Removed duplicate nodes; now relies on `openarm.bimanual.launch.py` |
| H | VLA mock returned unreachable orientation `[0, 1, 0, 0]` | `vla_pose_bridge.py`, `parabolic_trajectory.py` | Changed to `[0, 0, 0, 1]`; planner now uses target orientation for all waypoints |

### Files Modified

```
openarm_moveit_stress/
├── launch/stress_test.launch.py          # Removed RSP + JSP nodes
├── openarm_moveit_stress/
│   ├── stress_test_orchestrator.py       # API fixes (A, C, D)
│   ├── parabolic_trajectory.py           # Rewrote trajectory planner (B, H)
│   └── collision_scene_manager.py        # Frame + geometry fixes (F)

openarm_vla_mock/
├── openarm_vla_mock/
│   ├── camera_tf_publisher.py            # base_link → world (E)
│   └── vla_pose_bridge.py               # base_link → world, orientation fix, shutdown fix (E, H)
```

---

## 2. Current Status

### What Works
- ✅ MoveItPy initializes correctly with OMPL pipeline
- ✅ Collision scene loads (ground plane only in sim mode)
- ✅ VLA mock server (`vla_infer`) responds with poses in `camera_link` frame
- ✅ VLA pose bridge transforms `camera_link` → `world` correctly
- ✅ Orchestrator FSM transitions: `INIT → VLA_INFER → PLAN_TO_A`
- ✅ `openarm.bimanual.launch.py use_fake_hardware:=true` provides fake controllers
- ✅ No more Python `AttributeError`, `TypeError`, or frame-not-found crashes

### What Does NOT Work Yet
- ❌ **OMPL cannot find IK solutions for the goal poses** — `Unable to sample any valid states for goal tree` persists even after orientation fixes
- ❌ Robot does not move in RViz during the stress test

### Root Cause of Remaining IK Failure

The OMPL planner times out trying to find inverse kinematics solutions for the goal poses. Possible reasons:

1. **Goal poses may be outside the arm's reachable workspace.** The VLA mock generates random XY offsets in camera frame, which after the `world` → camera transform, may place the target outside the left arm's kinematic reach envelope.

2. **The `pose_link` may be wrong.** Currently set to `openarm_left_link7`, but the SRDF/MoveIt config may expect `openarm_left_hand_tcp` as the end-effector link for IK. This needs verification against the MoveIt config's `tip_link`.

3. **Joint limits may be too restrictive.** The `v10` arm config at `openarm_description/config/arm/v10/joint_limits.yaml` may have tight limits that prevent reaching the requested poses.

4. **Missing IK solver plugin.** The MoveIt config may not have a proper IK solver (like KDL or TracIK) configured for the `left_arm` group, causing OMPL's internal IK sampling to fail silently.

---

## 3. How to Launch (Current Setup)

### Terminal 1: Fake Hardware Backend
```bash
source ~/ros2_ws/install/setup.bash
ros2 launch openarm_bringup openarm.bimanual.launch.py use_fake_hardware:=true
```

### Terminal 2: VLA Mock Services
```bash
source ~/ros2_ws/install/setup.bash
ros2 run openarm_vla_mock camera_tf &
ros2 run openarm_vla_mock vla_infer &        # NOT vla_mock_server
ros2 run openarm_vla_mock vla_pose_bridge
```

### Terminal 3: Stress Test Orchestrator + RViz
```bash
source ~/ros2_ws/install/setup.bash
ros2 launch openarm_moveit_stress stress_test.launch.py
```

### Terminal 4: Thermal Watchdog (optional)
```bash
source ~/ros2_ws/install/setup.bash
ros2 run openarm_hw_control thermal_watchdog
```

---

## 4. Next Steps to Fix the IK Problem

### Step 1: Verify the IK solver and tip link
```bash
# Check what IK solver is configured
cat ~/ros2_ws/src/openarm_bimanual_moveit_config/config/kinematics.yaml
```
Look for `kinematics_solver` (should be `kdl_kinematics_plugin/KDLKinematicsPlugin` or `trac_ik`) and `tip_link` for the `left_arm` group.

### Step 2: Test with a known-reachable joint-space goal
Instead of using `set_goal_state(pose_stamped_msg=...)`, try:
```python
self.left_arm.set_goal_state(configuration_name="hands_up")
```
If this plans successfully, the IK solver is the bottleneck (not OMPL itself).

### Step 3: Validate the VLA mock output range
Add logging to `stress_test_orchestrator.py` in `PLAN_TO_A` to print the exact goal pose:
```python
self.get_logger().info(f"Goal pose: x={hover_pose.pose.position.x:.3f}, "
                       f"y={hover_pose.pose.position.y:.3f}, "
                       f"z={hover_pose.pose.position.z:.3f}")
```
Then compare against the arm's reachable workspace (radius ~0.64m from shoulder).

### Step 4: Re-enable collision objects for real hardware
In `collision_scene_manager.py`, uncomment the desk and pillar objects when `use_fake_hardware:=false`. The home pose collision issue only exists in simulation with all-zeros joints.

---

## 5. Key API Reference (MoveItPy on Humble)

These are confirmed by reading the C++ pybind11 source at `~/ros2_ws/src/moveit2/moveit_py/src/`:

| Method | Correct Signature |
|--------|-------------------|
| `MoveItPy.execute()` | `execute(group_name: str, robot_trajectory, blocking: bool = True)` |
| `PlanningComponent.set_goal_state()` | `set_goal_state(pose_stamped_msg=PoseStamped, pose_link="link_name")` |
| `PlanningComponent.plan()` | `plan(plan_params: PlanRequestParameters)` — requires explicit `planning_pipeline="ompl"` |
| `PlanningSceneMonitor.read_write()` | Context manager; required for `current_state` access (not `read_only()`) |

### Important Notes
- `.pyi` stub files are often incomplete — always cross-reference with C++ bindings
- `compute_cartesian_path` is NOT exposed in MoveItPy Python API
- The URDF root frame is `world`, NOT `base_link`
- The `scipy` NumPy version warning is benign (NumPy 1.26.4 vs Scipy requirement)
- `camera_link`/`base_link` "Unable to transform" warnings from external mock nodes are benign

---

## 6. Build Commands

```bash
# Rebuild after any code change
cd ~/ros2_ws && colcon build --symlink-install --packages-select openarm_moveit_stress openarm_vla_mock

# Source after rebuild
source ~/ros2_ws/install/setup.bash
```
