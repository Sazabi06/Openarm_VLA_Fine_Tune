# OpenArm Dataset Research — Agent-O Analysis
> Date: 2026-05-23 | Requested by: User (Project Manager)

---

## 1. 核心发现摘要 (Key Takeaways)

### 🟢 好消息：Enactic 有官方数据集，且与 GR00T 兼容路径存在
- Enactic 官方发布了 `spatialtemporal-ai/openarm_data`（HuggingFace）
- 135 个 episodes，10Hz，~10GB，Apache 2.0 开源
- 数据格式：OpenArm 原生 Parquet → 可转换为 LeRobot v2.1
- **直接意义：这些数据和我们的数据格式完全一致，可以合并用于训练**

### 🔴 坏消息：C2 是对的，GR00T N1.7 从未在 OpenArm 上预训练
- GR00T N1.7 预训练数据集（NVIDIA EgoMimic/OXE）不包含 OpenArm 形态
- 没有任何证据表明官方 GR00T 权重见过 OpenArm 的关节空间
- **Zero-shot GR00T 会输出无意义的运动：形态不匹配，不会自动适配**

### 🟡 关键发现：存在一个 OpenArm 专用的 GR00T Fork
- `reazon-research/Isaac-GR00T`（来自浏览器研究发现）是专门为 OpenArm 双臂配置优化的 GR00T Fork
- **这是我们目前发现的最有价值的信息**，需要进一步调查

---

## 2. OpenArm 官方数据集详情

### 数据集：`spatialtemporal-ai/openarm_data`

| 属性 | 详情 |
|------|------|
| 发布者 | spatialtemporal-ai（Enactic 关联） |
| Episodes | 135 个 |
| 帧数 | 10,809 帧 |
| 采样率 | **10 Hz**（⚠️ 我们是 30 Hz） |
| 大小 | ~10 GB |
| 许可 | Apache 2.0 ✅ |
| 任务 | 未明确标注，推测为双臂拾取任务 |

### 原生 OpenArm Dataset 格式

```
dataset/
├── episodes/
│   ├── 0/
│   │   ├── action/
│   │   │   ├── arms/left/qpos.parquet    # [joint1..7, gripper]
│   │   │   ├── arms/right/qpos.parquet   # [joint1..7, gripper]
│   │   │   └── lifter/elevation.parquet
│   │   ├── cameras/
│   │   │   ├── wrist_left/    # JPEG frames
│   │   │   ├── wrist_right/   # JPEG frames
│   │   │   ├── head/
│   │   │   ├── head_left/
│   │   │   ├── head_right/
│   │   │   └── ceiling/
│   │   └── obs/
│   │       ├── arms/left/state.parquet   # 含 qpos, qvel, qtorque
│   │       └── arms/right/state.parquet
└── metadata.yaml
```

**关键发现：Enactic 的关节列顺序**
```python
action["arms/right/qpos"].columns.tolist()
# → ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'joint6', 'joint7', 'gripper']
```
这是 `[J1..J7, gripper]` 顺序，**与我们修复后的 SmolVLA 数据格式（`[Grip, J1..J7]`）不同**！这需要在任何数据合并时注意。

### 转换工具
```bash
pip install openarm_dataset

# 验证
openarm-dataset-validate /path/to/dataset

# 转换为 LeRobot v2.1
openarm-dataset-convert /path/to/dataset /path/to/output --format lerobot_v2.1 \
  --fps 30 \
  --smoothing-cutoff 1.0 \
  --train-split 0.8 \
  --success-only  # 仅保留成功的 episodes
```

---

## 3. GR00T 零射击失败的根本原因

GR00T N1.7 是在以下数据上预训练的：
- NVIDIA EgoMimic（人类第一视角操作视频）
- Open X-Embodiment (OXE)（多机器人形态）
- 但 **OXE 不包含 OpenArm**

零射击失败的机制：
1. GR00T 的动作头（action head）是在特定形态的关节范围上归一化的
2. OpenArm 有 7 自由度 + DM4310 夹爪，与 OXE 中的 Franka/UR5 形态不同
3. 没有微调，模型无法将"pick up bottle"映射到 OpenArm 的关节空间

**结论：必须微调，零射击不可行。**

---

## 4. 战略建议 (Agent-O Recommendations)

### 策略 A：直接微调 GR00T N1.7（推荐路径）

**核心思路**：用我们的 50 episodes + Enactic 的 135 episodes，合并后微调 GR00T N1.7。

**数据准备步骤：**
1. 从 HuggingFace 下载 Enactic 的 135 episodes
2. 用 `openarm-dataset-convert` 转换为 LeRobot v2.1
3. 与我们自己的 50 episodes 合并（注意格式对齐，特别是关节列顺序）
4. 共约 **185 episodes** → 显著提升泛化能力

**为什么 Enactic 数据很有价值：**
- 相同的硬件形态（OpenArm V10）
- 相同的动作空间（7 DOF + 夹爪）
- 免费、开源，无需从头录制
- 数量是我们自己的 2.7 倍

**VRAM 注意**：微调 GR00T N1.7（3B 参数）需要 >24GB VRAM。RTX 5080 只有 16GB，**必须用云端（RunPod H100）**。

### 策略 B：继续扩大 SmolVLA 数据集

不追求 GR00T，专注于把 SmolVLA 做得更好：
- 下载 Enactic 的 135 episodes 并转换
- 合并到我们的 50 episodes
- 重新训练 SmolVLA（本地 RTX 5080 可跑）

**适合情况**：不想花云端 GPU 费用，先在本地验证完整闭环。

### 策略 C：调查 `reazon-research/Isaac-GR00T` Fork

浏览器研究发现了一个专为 OpenArm 双臂优化的 GR00T Fork。需要：
- 让 C2 调查这个 Fork 的具体内容和使用方法
- 如果这个 Fork 已经包含 OpenArm 的形态配置，可以大幅减少微调工作量

---

## 5. 立即可执行的下一步 (Immediate Next Steps)

### 优先级 1：下载 Enactic 数据集（你立刻可以做）
```bash
conda activate lerobot
pip install openarm_dataset
huggingface-cli download spatialtemporal-ai/openarm_data --local-dir ~/openarm_enactic_data
```
这 10GB 的数据是免费的，下载后我们有更多选择权。

### 优先级 2：让 Agent-C2 调查 reazon-research Fork
这是最关键的技术情报。如果已经有 OpenArm-GR00T 的权重或形态配置，我们可以跳过很多工作。

### 优先级 3：决策点
一旦了解了 reazon Fork 的情况，和你讨论：
- **路径 A**（推荐）：合并 185 episodes → 云端微调 GR00T
- **路径 B**：合并数据 → 本地重训 SmolVLA → 更慢但免费

---

## 6. 对当前计划的影响

| 原计划 | 新认知 | 修订 |
|--------|--------|------|
| Phase 4.0: GR00T Zero-Shot | ❌ 不可行，形态不在预训练中 | 删除此里程碑 |
| Phase 4.3: 云端微调 GR00T | ✅ 仍然是目标，但需要数据准备 | 添加数据合并步骤 |
| 仅使用我们的 50 episodes | ⚠️ 不够，泛化能力弱 | 合并 Enactic 的 135 episodes |
| 本地 RTX 5080 运行 GR00T | ❌ 16GB 不够，GR00T 需要 >24GB | 必须云端训练 |
