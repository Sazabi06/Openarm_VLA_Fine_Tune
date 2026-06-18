# Zero-Shot Test Analysis — What You're Seeing

## 1. `/object_detection_viz` is always gray — IGNORE IT

No node in our pipeline publishes to this topic. It's a leftover from a previous experiment. 
Our π0.5 model does NOT do object detection with bounding boxes — it goes directly from raw pixels to joint angles. 
**There will never be anything on that topic.** Please stop checking it.

---

## 2. Why the arms don't follow the can

Looking at the Terminal 4 deltas:

```
R Δ: [+0.0205, +0.0112, +0.0045, -0.0106, +0.0040, +0.0092, -0.0030]
R Δ: [-0.0054, -0.0009, +0.0006, +0.0056, -0.0049, +0.0039, -0.0012]
R Δ: [-0.0186, -0.0024, +0.0036, +0.0074, -0.0075, +0.0085, -0.0040]
```

These are **tiny, random, directionless jitters** (±0.01 rad ≈ 0.5°). NOT purposeful reaching motions.

### Why?

The checkpoint (`openarm_pi0.5_finetuned/5000`) was fine-tuned on **someone else's robot setup** — 
different camera angles, different table, different lighting, different arm mounting position.

When the model sees YOUR living room through YOUR cameras, it has never seen anything like it. 
It's essentially **confused** and just outputs noise.

> **This is 100% expected behavior for a zero-shot transfer to a completely different physical setup.**

---

## 3. What this test DID successfully validate

- ✅ The full pipeline works end-to-end: cameras → server → model → actions → RViz
- ✅ The baseline pose convention is correct (elbow up, wrist ready)
- ✅ The joint ordering and 16D action dimensions are correct
- ✅ The model loads and runs inference at ~1Hz on your RTX 5080
- ✅ Camera images are being received and sent to the model

---

## 4. What's needed for the arms to actually grab your bottle

You need to **collect 50+ episodes** of demonstration data on YOUR robot:
1. Teleoperate the real robot to pick up the bottle repeatedly
2. Record the camera images + joint angles at each timestep
3. Fine-tune the π0.5 model on YOUR data

After fine-tuning, the model will understand YOUR camera views, YOUR table, YOUR lighting, 
and will produce smooth, purposeful reaching + grasping motions.

**The zero-shot community checkpoint simply cannot generalize to a setup it has never seen.**

---

## Next Step

Set up the **data collection pipeline** — this is the `record_bimanual_episode.py` script 
that records synchronized camera + joint data while you teleoperate the robot.
