#!/bin/bash
# ═══════════════════════════════════════════════════════════════
#  GR00T N1.7 Fine-Tuning for OpenArm — RunPod A100 80GB
# ═══════════════════════════════════════════════════════════════
#
# Prerequisites:
#   1. RunPod A100 80GB instance (pytorch:2.4.0-py3.10-cuda12.4.0-ubuntu22.04)
#   2. Upload dataset:
#        rsync -avzP ~/openarm_groot_v21/ runpod:/workspace/openarm_groot_v21/
#   3. Upload modality config:
#        scp ~/Isaac-GR00T/examples/OpenArm/openarm_config.py runpod:/workspace/
#   4. Set HF_TOKEN env var for gated model access:
#        export HF_TOKEN="hf_xxx"
#   5. Set WANDB_API_KEY for real-time monitoring (optional):
#        export WANDB_API_KEY="your_wandb_api_key"
#
# Usage:
#   chmod +x finetune_n17_runpod.sh
#   ./finetune_n17_runpod.sh [DATASET_PATH] [OUTPUT_DIR]
#
# Defaults:
#   DATASET_PATH = /workspace/openarm_groot_v21
#   OUTPUT_DIR   = /workspace/outputs/openarm_n17
#
# Estimated: ~2 hours, ~$2-3 on A100 80GB
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

# ── Arguments ──
DATASET_PATH="${1:-/workspace/openarm_groot_v21}"
OUTPUT_DIR="${2:-/workspace/outputs/openarm_n17}"
MODALITY_CONFIG="${3:-/workspace/openarm_config.py}"
BASE_MODEL="nvidia/GR00T-N1.7-3B"

# ── Constants ──
MAX_STEPS=2000
BATCH_SIZE=32
SAVE_STEPS=500
LR=1e-4
NUM_GPUS=1

echo "═══════════════════════════════════════════════════════"
echo "  GR00T N1.7 Fine-Tuning — OpenArm V10"
echo "═══════════════════════════════════════════════════════"
echo "  Dataset:    $DATASET_PATH"
echo "  Output:     $OUTPUT_DIR"
echo "  Config:     $MODALITY_CONFIG"
echo "  Base model: $BASE_MODEL"
echo "  Steps:      $MAX_STEPS (save every $SAVE_STEPS)"
echo "  Batch:      $BATCH_SIZE"
echo "  LR:         $LR"
echo "  GPUs:       $NUM_GPUS"
echo ""
echo "  Estimated: ~2 hours, ~\$2-3 on A100 80GB"
echo "═══════════════════════════════════════════════════════"

# ── Step 1: Install Isaac-GR00T ──
echo ""
echo "📦 Step 1: Installing Isaac-GR00T..."
if [ ! -d "/workspace/Isaac-GR00T" ]; then
    cd /workspace
    git clone https://github.com/NVIDIA/Isaac-GR00T.git
    cd Isaac-GR00T
    pip install -e ".[finetune]"
    pip install tyro jsonlines
else
    echo "  ✅ Isaac-GR00T already installed"
    cd /workspace/Isaac-GR00T
fi

# Copy our ffmpeg-patched launch script
cp /workspace/launch_finetune_ffmpeg.py /workspace/Isaac-GR00T/launch_finetune_ffmpeg.py 2>/dev/null \
    || echo "  ⚠️  launch_finetune_ffmpeg.py not found — will use stock launcher"

# ── Step 2: Download base model ──
echo ""
echo "📥 Step 2: Downloading base model..."
if [ -z "${HF_TOKEN:-}" ]; then
    echo "  ⚠️  HF_TOKEN not set. If model is gated, set: export HF_TOKEN=hf_xxx"
fi
python3 -c "
from huggingface_hub import snapshot_download
import os
token = os.environ.get('HF_TOKEN', None)
path = snapshot_download('${BASE_MODEL}', token=token, local_dir='/workspace/gr00t_n17_base')
print(f'  ✅ Model downloaded to: {path}')
" 2>&1

# ── Step 3: Validate dataset ──
echo ""
echo "🔍 Step 3: Validating dataset..."
python3 -c "
import json, os
info = json.load(open('${DATASET_PATH}/meta/info.json'))
mod = json.load(open('${DATASET_PATH}/meta/modality.json'))
print(f'  Version:  {info[\"codebase_version\"]}')
print(f'  Episodes: {info[\"total_episodes\"]}')
print(f'  Frames:   {info[\"total_frames\"]}')
print(f'  State:    arm=[{mod[\"state\"][\"single_arm\"][\"start\"]}:{mod[\"state\"][\"single_arm\"][\"end\"]}], gripper=[{mod[\"state\"][\"gripper\"][\"start\"]}:{mod[\"state\"][\"gripper\"][\"end\"]}]')
n_vids = len(list(os.popen(f'find ${DATASET_PATH}/videos -name \"*.mp4\"').read().split()))
print(f'  Videos:   {n_vids}')
assert info['codebase_version'] == 'v2.1', 'Expected v2.1'
assert n_vids > 0, 'No videos found'
print('  ✅ Dataset valid')
"

# ── Step 4: Generate stats (if needed) ──
echo ""
echo "📊 Step 4: Generating dataset statistics..."
cd /workspace/Isaac-GR00T
python3 gr00t/data/stats.py \
    --dataset-path "$DATASET_PATH" \
    --embodiment-tag new_embodiment \
    --modality-config-path "$MODALITY_CONFIG"
echo "  ✅ Stats generated"

# ── Step 5: Launch fine-tuning ──
echo ""
echo "🚀 Step 5: Launching fine-tuning..."
echo "  Start time: $(date)"
echo ""

cd /workspace/Isaac-GR00T

# Use our ffmpeg-patched wrapper (avoids torchcodec crash)
LAUNCHER="launch_finetune_ffmpeg.py"
if [ ! -f "$LAUNCHER" ]; then
    echo "  ⚠️  Wrapper not found, falling back to stock launcher"
    LAUNCHER="gr00t/experiment/launch_finetune.py"
fi

python3 "$LAUNCHER" \
    --base-model-path /workspace/gr00t_n17_base \
    --dataset-path "$DATASET_PATH" \
    --embodiment-tag new_embodiment \
    --modality-config-path "$MODALITY_CONFIG" \
    --output-dir "$OUTPUT_DIR" \
    --experiment-name "openarm_pickup_v1" \
    --max-steps "$MAX_STEPS" \
    --global-batch-size "$BATCH_SIZE" \
    --save-steps "$SAVE_STEPS" \
    --save-total-limit 3 \
    --learning-rate "$LR" \
    --num-gpus "$NUM_GPUS" \
    --tune-llm false \
    --tune-visual false \
    --tune-projector true \
    --tune-diffusion-model true \
    --dataloader-num-workers 4 \
    --use-wandb true \
    --wandb-project "openarm-groot-n17"

echo ""
echo "═══════════════════════════════════════════════════════"
echo "  🎉 Fine-tuning complete!"
echo "  End time: $(date)"
echo "  Output:   $OUTPUT_DIR"
echo ""
echo "  Next steps:"
echo "  1. Find best checkpoint: ls $OUTPUT_DIR/checkpoint-*"
echo "  2. Download to local machine:"
echo "     rsync -avzP runpod:$OUTPUT_DIR/checkpoint-${MAX_STEPS}/ ~/openarm_n17_checkpoint/"
echo "  3. Test on real robot:"
echo "     python groot_live_test.py --model ~/openarm_n17_checkpoint"
echo "═══════════════════════════════════════════════════════"
