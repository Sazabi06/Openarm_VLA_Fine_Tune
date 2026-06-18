# Training Data

## LeRobot Dataset (included)

The `lerobot_dataset/` directory contains 50 episodes of kinesthetic demonstration data
in LeRobot v3 parquet format, ready for SmolVLA / GR00T N1.7 fine-tuning.

- **Task**: "Pick up the bottle" (right arm)
- **Episodes**: 50
- **Cameras**: D435i head + D405 right wrist
- **Recording rate**: 30 Hz
- **Format**: Parquet + JSONL metadata

## Raw Recording Data (NOT included — too large)

The raw recording data (50 episodes × camera images) is ~25 GB and is stored separately.

**Path on recording machine**: `~/lerobot_data/`

Each episode directory contains:
```
episode_XXXX/
├── joints.csv          # Joint positions at 30Hz
├── metadata.json       # Task description, timestamps
├── head_cam/           # D435i head camera images (640×480 PNG)
└── wrist_cam/          # D405 wrist camera images (640×480 PNG)
```

To regenerate the parquet dataset from raw data:
```bash
conda activate lerobot
python3 scripts/convert_to_lerobot.py \
  --input ~/lerobot_data \
  --output ~/lerobot_dataset \
  --repo-id local/openarm_bottle_pickup
```
