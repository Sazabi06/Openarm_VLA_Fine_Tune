#!/usr/bin/env python3
"""
Convert OpenArm LeRobot v3 dataset to GR00T-flavored LeRobot v2.1 format.

Input:  ~/lerobot_dataset/          (LeRobot v3, images stored inline in parquet)
Output: ~/openarm_groot_v21/        (GR00T-flavored LeRobot v2.1)

Processes ONE EPISODE AT A TIME to avoid OOM on large inline-image parquets.

Usage:
  conda activate gr00t
  python convert_lerobot_v3_to_groot_v21.py [--input ~/lerobot_dataset] [--output ~/openarm_groot_v21]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import pyarrow.parquet as pq


# ═══════════════════════════════════════════════════════
# Camera mapping: our LeRobot v3 key → GR00T v2.1 key
# ═══════════════════════════════════════════════════════
CAMERA_MAPPING = {
    "observation.images.head_cam": "observation.images.front",
    "observation.images.wrist_cam": "observation.images.wrist",
}

# Language variations for data augmentation
TASK_DESCRIPTIONS = [
    "Pick up the bottle",
    "Pick up the can",
    "Pick up the object",
    "Grab the item on the table",
    "Pick up the cell phone",
]


def encode_video_ffmpeg(frames: list[np.ndarray], output_path: Path, fps: int = 30):
    """Encode frames to MP4. Uses ffmpeg for H.264 if available, else falls back to cv2 mp4v."""

    if not frames:
        raise ValueError("No frames to encode")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    h, w = frames[0].shape[:2]

    # Check if ffmpeg is available
    has_ffmpeg = shutil.which("ffmpeg") is not None

    if has_ffmpeg:
        # Stage 1: Write with cv2 (reliable)
        tmp_path = output_path.with_suffix(".tmp.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(tmp_path), fourcc, fps, (w, h))
        for frame in frames:
            writer.write(frame)
        writer.release()

        # Stage 2: Re-encode to H.264 with ffmpeg
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(tmp_path),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-preset", "fast",
            "-crf", "23",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        tmp_path.unlink(missing_ok=True)

        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg re-encode failed: {result.stderr}")
    else:
        # Fallback: write directly with cv2 (mp4v codec, no H.264)
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(output_path), fourcc, fps, (w, h))
        for frame in frames:
            writer.write(frame)
        writer.release()



def decode_image(img_data) -> np.ndarray:
    """Decode an image from the parquet {bytes, path} struct."""
    if img_data is None:
        return np.zeros((480, 640, 3), dtype=np.uint8)

    raw = img_data.get("bytes") if isinstance(img_data, dict) else None
    if raw is None:
        return np.zeros((480, 640, 3), dtype=np.uint8)

    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return np.zeros((480, 640, 3), dtype=np.uint8)
    return img


def get_episode_boundaries(pq_path: Path) -> dict[int, tuple[int, int]]:
    """Scan parquet to find row ranges for each episode (without loading images)."""
    pf = pq.ParquetFile(pq_path)
    ep_lengths: dict[int, int] = {}  # ep → count

    for batch in pf.iter_batches(batch_size=2000, columns=["episode_index"]):
        eps = batch.to_pydict()["episode_index"]
        for ep in eps:
            ep_lengths[ep] = ep_lengths.get(ep, 0) + 1

    return ep_lengths  # ep_idx → frame_count


def _detect_source_ordering(info_v3: dict) -> str:
    """Detect whether the source parquet stores [grip, J1..J7] or [J1..J7, grip].
    
    LeRobot v3 stores features in ALPHABETICAL order of their names.
    If names = ['joint1', ..., 'joint7', 'gripper'], the parquet actually
    stores as ['gripper', 'joint1', ..., 'joint7'] (alphabetical).
    
    Returns: 'gripper_first' or 'gripper_last'
    """
    names = info_v3.get("features", {}).get("observation.state", {}).get("names", [])
    if not names:
        print("  ⚠️  No names in info.json — assuming gripper_first (LeRobot v3 default)")
        return "gripper_first"
    
    # LeRobot v3 stores alphabetically regardless of info.json declaration order
    sorted_names = sorted(names)
    if sorted_names[0].lower().startswith("grip"):
        print(f"  📋 Source ordering: ALPHABETICAL → gripper_first")
        print(f"     Declared: {names}")
        print(f"     Stored:   {sorted_names}")
        return "gripper_first"
    else:
        print(f"  📋 Source ordering: joints_first")
        return "gripper_last"


def convert_dataset(input_dir: Path, output_dir: Path, fps: int = 30):
    """Convert OpenArm LeRobot v3 → GR00T-flavored LeRobot v2.1."""

    print("=" * 60)
    print("  LeRobot v3 → GR00T v2.1 Converter")
    print("=" * 60)
    print(f"  Input:  {input_dir}")
    print(f"  Output: {output_dir}")

    # ── Load v3 metadata ──
    with open(input_dir / "meta" / "info.json") as f:
        info_v3 = json.load(f)

    total_episodes = info_v3["total_episodes"]
    total_frames = info_v3["total_frames"]
    fps = info_v3.get("fps", fps)
    print(f"  Episodes: {total_episodes}, Frames: {total_frames}, FPS: {fps}")

    # ── Detect source joint ordering ──
    source_ordering = _detect_source_ordering(info_v3)

    # ── Create output directories ──
    if output_dir.exists():
        print(f"\n⚠️  Removing existing output: {output_dir}")
        shutil.rmtree(output_dir)

    output_dir.mkdir(parents=True)
    (output_dir / "meta").mkdir()
    (output_dir / "data" / "chunk-000").mkdir(parents=True)

    for groot_cam in CAMERA_MAPPING.values():
        (output_dir / "videos" / "chunk-000" / groot_cam).mkdir(parents=True)

    # ── Scan episode boundaries ──
    # LeRobot v3 can store data as either:
    #   (a) Single file: data/chunk-000/file-000.parquet (all episodes)
    #   (b) Per-episode: data/chunk-000/episode_000000.parquet (one per episode)
    single_pq = input_dir / "data" / "chunk-000" / "file-000.parquet"
    per_episode_pqs = sorted((input_dir / "data" / "chunk-000").glob("episode_*.parquet"))

    if single_pq.exists():
        use_per_episode = False
        print(f"\n📂 Data layout: single-file (file-000.parquet)")
        ep_bounds = get_episode_boundaries(single_pq)
    elif per_episode_pqs:
        use_per_episode = True
        print(f"\n📂 Data layout: per-episode ({len(per_episode_pqs)} parquet files)")
        ep_bounds = {}
        for pq_file in per_episode_pqs:
            ep_idx = int(pq_file.stem.split("_")[1])
            pf = pq.ParquetFile(pq_file)
            n_rows = sum(b.num_rows for b in pf.iter_batches(batch_size=10000, columns=["frame_index"]))
            ep_bounds[ep_idx] = n_rows
    else:
        raise FileNotFoundError(
            f"No parquet files found in {input_dir / 'data' / 'chunk-000'}. "
            f"Expected file-000.parquet or episode_*.parquet files."
        )
    print(f"  Found {len(ep_bounds)} episodes")

    # ── Process episodes one at a time ──
    episode_records = []
    global_idx = 0

    for ep_idx in sorted(ep_bounds.keys()):
        ep_len = ep_bounds[ep_idx]

        print(f"\n  Episode {ep_idx:3d}: {ep_len} frames")

        # Read this episode's data
        if use_per_episode:
            ep_pq_path = input_dir / "data" / "chunk-000" / f"episode_{ep_idx:06d}.parquet"
            pf = pq.ParquetFile(ep_pq_path)
            ep_rows = []
            for batch in pf.iter_batches(batch_size=500):
                batch_dict = batch.to_pydict()
                n = len(batch_dict["episode_index"])
                for i in range(n):
                    ep_rows.append({k: batch_dict[k][i] for k in batch_dict})
        else:
            pf = pq.ParquetFile(single_pq)
            ep_rows = []
            for batch in pf.iter_batches(batch_size=500):
                batch_dict = batch.to_pydict()
                n = len(batch_dict["episode_index"])
                for i in range(n):
                    if batch_dict["episode_index"][i] == ep_idx:
                        ep_rows.append({k: batch_dict[k][i] for k in batch_dict})
                if len(ep_rows) >= ep_len:
                    break

        if len(ep_rows) != ep_len:
            print(f"    ⚠️  Expected {ep_len} rows, got {len(ep_rows)}")
            ep_len = len(ep_rows)

        # ── Encode videos (one camera at a time) ──
        for our_cam, groot_cam in CAMERA_MAPPING.items():
            cam_frames = []
            for row in ep_rows:
                img = decode_image(row.get(our_cam))
                cam_frames.append(img)

            video_path = (output_dir / "videos" / "chunk-000" / groot_cam
                          / f"episode_{ep_idx:06d}.mp4")

            encode_video_ffmpeg(cam_frames, video_path, fps)
            size_kb = video_path.stat().st_size / 1024
            print(f"    ✅ {groot_cam.split('.')[-1]}: {len(cam_frames)} frames → {size_kb:.0f} KB")

            # Free frame memory immediately
            del cam_frames

        # ── Build per-episode parquet (no images) ──
        records = []
        for i, row in enumerate(ep_rows):
            raw_state = list(row["observation.state"])
            raw_action = list(row["action"])

            # Reorder based on detected source ordering
            if source_ordering == "gripper_first":
                # Source: [grip, J1, J2, ..., J7] → Target: [J1, J2, ..., J7, grip]
                reordered_state = raw_state[1:] + raw_state[:1]
                reordered_action = raw_action[1:] + raw_action[:1]
            else:
                # Source already [J1, J2, ..., J7, grip] → no reorder needed
                reordered_state = raw_state
                reordered_action = raw_action

            # ── SAFETY ASSERTIONS (prevent $40 contamination bugs) ──
            if i == 0 and ep_idx == 0:
                # Validate: after reordering, index 7 should be gripper (~0.0 or ~0.032)
                grip_val = reordered_state[7]
                assert abs(grip_val) < 0.1, (
                    f"JOINT ORDER BUG DETECTED! After reorder, state[7] = {grip_val:.4f}. "
                    f"Expected gripper (near 0.0 or 0.032). "
                    f"Source ordering was '{source_ordering}'. Raw state: {raw_state}"
                )
                # Validate: index 0 should be J1 (an arm angle, not near 0.0 always)
                j1_val = reordered_state[0]
                print(f"    🔍 REORDER VALIDATION (episode 0, frame 0):")
                print(f"       Raw source:  {[f'{v:.4f}' for v in raw_state]}")
                print(f"       Reordered:   {[f'{v:.4f}' for v in reordered_state]}")
                print(f"       state[0] (J1) = {j1_val:.4f}")
                print(f"       state[7] (grip) = {grip_val:.4f} ✅")

            records.append({
                "observation.state": reordered_state,
                "action": reordered_action,
                "timestamp": row.get("timestamp", i / fps),
                "annotation.human.task_description": row.get("task_index", 0),
                "task_index": row.get("task_index", 0),
                "annotation.human.validity": 1,
                "episode_index": ep_idx,
                "index": global_idx,
                "frame_index": i,
                "next.reward": 0.0,
                "next.done": (i == ep_len - 1),
            })
            global_idx += 1

        ep_df = pd.DataFrame(records)
        ep_parquet_path = (output_dir / "data" / "chunk-000"
                           / f"episode_{ep_idx:06d}.parquet")
        ep_df.to_parquet(ep_parquet_path, index=False)

        episode_records.append({
            "episode_index": ep_idx,
            "tasks": list(range(len(TASK_DESCRIPTIONS))),
            "length": ep_len,
        })

        # Free episode memory
        del ep_rows, records

    # ── Write meta/modality.json ──
    modality = {
        "state": {
            "single_arm": {
                "start": 0,
                "end": 7,
                "original_key": "observation.state",
            },
            "gripper": {
                "start": 7,
                "end": 8,
                "original_key": "observation.state",
            },
        },
        "action": {
            "single_arm": {
                "start": 0,
                "end": 7,
                "original_key": "action",
            },
            "gripper": {
                "start": 7,
                "end": 8,
                "original_key": "action",
            },
        },
        "video": {
            "front": {
                "original_key": "observation.images.front",
            },
            "wrist": {
                "original_key": "observation.images.wrist",
            },
        },
        "annotation": {
            "human.task_description": {
                "original_key": "task_index",
            },
            "human.validity": {},
        },
    }

    with open(output_dir / "meta" / "modality.json", "w") as f:
        json.dump(modality, f, indent=4)
    print("\n✅ meta/modality.json")

    # ── Write meta/info.json (v2.1) ──
    info_v2 = {
        "codebase_version": "v2.1",
        "robot_type": "openarm_v10",
        "total_episodes": len(episode_records),
        "total_frames": global_idx,
        "total_tasks": len(TASK_DESCRIPTIONS),
        "total_chunks": 1,
        "total_videos": len(episode_records) * len(CAMERA_MAPPING),
        "chunks_size": 1000,
        "fps": fps,
        "splits": {"train": f"0:{len(episode_records)}"},
        "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet",
        "video_path": "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4",
        "features": {
            "action": {
                "dtype": "float32",
                "names": [
                    "joint1.pos", "joint2.pos", "joint3.pos", "joint4.pos",
                    "joint5.pos", "joint6.pos", "joint7.pos", "gripper.pos",
                ],
                "shape": [8],
            },
            "observation.state": {
                "dtype": "float32",
                "names": [
                    "joint1.pos", "joint2.pos", "joint3.pos", "joint4.pos",
                    "joint5.pos", "joint6.pos", "joint7.pos", "gripper.pos",
                ],
                "shape": [8],
            },
            "observation.images.front": {
                "dtype": "video",
                "names": ["height", "width", "channel"],
                "shape": [480, 640, 3],
                "fps": fps,
                "video_info": {
                    "video.codec": "h264",
                    "video.pix_fmt": "yuv420p",
                    "has_audio": False,
                },
            },
            "observation.images.wrist": {
                "dtype": "video",
                "names": ["height", "width", "channel"],
                "shape": [480, 640, 3],
                "fps": fps,
                "video_info": {
                    "video.codec": "h264",
                    "video.pix_fmt": "yuv420p",
                    "has_audio": False,
                },
            },
        },
    }

    with open(output_dir / "meta" / "info.json", "w") as f:
        json.dump(info_v2, f, indent=4)
    print("✅ meta/info.json")

    # ── Write meta/tasks.jsonl (with language variations) ──
    with open(output_dir / "meta" / "tasks.jsonl", "w") as f:
        for i, desc in enumerate(TASK_DESCRIPTIONS):
            f.write(json.dumps({"task_index": i, "task": desc}) + "\n")
    print(f"✅ meta/tasks.jsonl ({len(TASK_DESCRIPTIONS)} task variations)")

    # ── Write meta/episodes.jsonl ──
    with open(output_dir / "meta" / "episodes.jsonl", "w") as f:
        for rec in episode_records:
            f.write(json.dumps(rec) + "\n")
    print(f"✅ meta/episodes.jsonl ({len(episode_records)} episodes)")

    # ── Copy stats.json from source ──
    src_stats = input_dir / "meta" / "stats.json"
    if src_stats.exists():
        shutil.copy2(src_stats, output_dir / "meta" / "stats.json")
        print("✅ meta/stats.json (copied from source)")
    else:
        print("⚠️  No stats.json in source — will need to generate")

    # ── Summary ──
    print("\n" + "=" * 60)
    print(f"  🎉 Conversion complete!")
    print(f"     {len(episode_records)} episodes, {global_idx} frames")
    print(f"     {len(episode_records) * len(CAMERA_MAPPING)} videos (H.264)")
    print(f"     Output: {output_dir}")
    print("=" * 60)


def validate_output(output_dir: Path):
    """Quick sanity check on the converted dataset."""
    print("\n🔍 Validating output...")

    required = [
        "meta/info.json", "meta/modality.json",
        "meta/tasks.jsonl", "meta/episodes.jsonl", "meta/stats.json",
        "data/chunk-000/episode_000000.parquet",
        "videos/chunk-000/observation.images.front/episode_000000.mp4",
        "videos/chunk-000/observation.images.wrist/episode_000000.mp4",
    ]

    all_ok = True
    for f in required:
        path = output_dir / f
        exists = path.exists()
        status = "✅" if exists else "❌"
        size = path.stat().st_size if exists else 0
        print(f"  {status} {f} ({size:,} bytes)")
        if not exists:
            all_ok = False

    # Check info.json
    with open(output_dir / "meta" / "info.json") as f:
        info = json.load(f)
    assert info["codebase_version"] == "v2.1", f"Version: {info['codebase_version']}"
    print(f"  ✅ codebase_version: v2.1")
    print(f"  ✅ episodes: {info['total_episodes']}, frames: {info['total_frames']}")

    # Check modality.json
    with open(output_dir / "meta" / "modality.json") as f:
        mod = json.load(f)
    assert mod["state"]["single_arm"]["start"] == 0
    assert mod["state"]["single_arm"]["end"] == 7
    assert mod["state"]["gripper"]["start"] == 7
    assert mod["state"]["gripper"]["end"] == 8
    assert mod["action"]["single_arm"]["start"] == 0
    assert mod["action"]["single_arm"]["end"] == 7
    assert mod["action"]["gripper"]["start"] == 7
    assert mod["action"]["gripper"]["end"] == 8
    print(f"  ✅ modality.json: arm=[0:7], gripper=[7:8]")

    # Check first episode parquet
    df = pd.read_parquet(output_dir / "data" / "chunk-000" / "episode_000000.parquet")
    state = df["observation.state"].iloc[0]
    action = df["action"].iloc[0]
    assert len(state) == 8, f"State dim: {len(state)}"
    assert len(action) == 8, f"Action dim: {len(action)}"
    print(f"  ✅ Episode 0: {len(df)} frames, state[8], action[8]")

    # ── CRITICAL: Cross-validate with source data ──
    src_info_path = None
    for candidate in [output_dir.parent / "lerobot_dataset", Path.home() / "lerobot_dataset"]:
        if (candidate / "meta" / "info.json").exists():
            src_info_path = candidate
            break
    
    if src_info_path:
        src_pq = list((src_info_path / "data").rglob("episode_000000.parquet"))
        if src_pq:
            src_df = pd.read_parquet(src_pq[0])
            src_state = list(src_df["observation.state"].iloc[0])
            out_state = list(state)
            print(f"  🔍 SOURCE vs OUTPUT comparison (episode 0, frame 0):")
            print(f"     Source: {[f'{v:.4f}' for v in src_state]}")
            print(f"     Output: {[f'{v:.4f}' for v in out_state]}")
            # Verify gripper is last in output
            assert abs(out_state[7]) < 0.1, (
                f"Gripper sanity check failed! output[7]={out_state[7]:.4f} (expected ~0.0)"
            )
            print(f"  ✅ Gripper at index 7: {out_state[7]:.4f} (correct position)")
    else:
        print(f"  ⚠️  Source dataset not found for cross-validation")

    # Check video is readable
    for cam in ["front", "wrist"]:
        vpath = output_dir / f"videos/chunk-000/observation.images.{cam}/episode_000000.mp4"
        cap = cv2.VideoCapture(str(vpath))
        ret, frame = cap.read()
        if ret:
            print(f"  ✅ Video {cam}: {frame.shape}, {int(cap.get(cv2.CAP_PROP_FRAME_COUNT))} frames")
        else:
            print(f"  ❌ Video {cam}: decode failed!")
            all_ok = False
        cap.release()

    # Count total output files
    n_parquets = len(list((output_dir / "data").rglob("*.parquet")))
    n_videos = len(list((output_dir / "videos").rglob("*.mp4")))
    print(f"  ✅ Total: {n_parquets} parquets, {n_videos} videos")

    if all_ok:
        print("\n🎉 ALL VALIDATION CHECKS PASSED")
    else:
        print("\n❌ Some checks failed!")

    return all_ok


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Convert OpenArm LeRobot v3 → GR00T v2.1"
    )
    parser.add_argument(
        "--input", type=Path, default=Path.home() / "lerobot_dataset",
        help="Path to v3 dataset (default: ~/lerobot_dataset)",
    )
    parser.add_argument(
        "--output", type=Path, default=Path.home() / "openarm_groot_v21",
        help="Path for v2.1 output (default: ~/openarm_groot_v21)",
    )
    parser.add_argument("--fps", type=int, default=30, help="Video FPS")
    parser.add_argument("--skip-validate", action="store_true",
                        help="Skip post-conversion validation")
    args = parser.parse_args()

    convert_dataset(args.input, args.output, args.fps)

    if not args.skip_validate:
        validate_output(args.output)
