# 备份审计报告：5月11日 vs 现在

## 1. 上次备份时间

**上次备份日期：2026年5月11日 19:32**

备份位置：`/media/user/New Volume/Openarm_Impedance Controller/`
数据备份：`/media/user/New Volume/lerobot_data/`（50集，25GB）

---

## 2. 备份里已有什么 vs 现在多了什么

### openarm_vla 包（变化最大）

| 文件 | 备份里有？ | 说明 |
|------|----------|------|
| `vla_inference_node.py` | ✅ 有 | Phase 3 基础 SmolVLA 推理 |
| `vla_action_executor.py` | ✅ 有 | 动作执行器 |
| `VLA_TEST.md` | ✅ 有 | 测试文档 |
| `training_data_recording.md` | ✅ 有 | 录制指南 |
| `smolvla_config.yaml` | ✅ 有 | SmolVLA 配置 |
| **`vla_bridge_node.py`** | ❌ **新增** | UDP 桥接节点（ROS2↔conda） |
| **`vla_server.py`** | ❌ **新增** | SmolVLA 推理服务器 |
| **`gr00t_inference.py`** | ❌ **新增** | GR00T N1.7 推理脚本 |
| **`groot_rviz_bridge.py`** | ❌ **新增** | GR00T RViz 桥接 |
| **`convert_lerobot_v3_to_groot_v21.py`** | ❌ **新增** | 数据格式转换 |
| **`diagnose_model.py`** | ❌ **新增** | 模型诊断工具 |
| **`camera_check.py`** | ❌ **新增** | 相机验证 |
| **`compare_inference_vs_gt.py`** | ❌ **新增** | 推理 vs 真值对比 |
| **`validate_dataset.py`** | ❌ **新增** | 数据集验证 |
| **`launch_finetune_ffmpeg.py`** | ❌ **新增** | 微调启动脚本 |
| **`replay_on_robot.py`** | ❌ **新增** | 真机回放 |
| **`replay_training_episode.py`** | ❌ **新增** | 训练数据回放 |
| **`test_finetuned_model.py`** | ❌ **新增** | 微调模型测试 |
| **`test_groot_load.py`** | ❌ **新增** | GR00T 加载测试 |
| **`view_cameras.py`** | ❌ **新增** | 相机预览 |
| **`display_vla.launch.py`** | ❌ **新增** | VLA RViz launch |
| **`GROOT_INFERENCE_WALKTHROUGH.md`** | ❌ **新增** | GR00T 部署指南 |
| **`AGENT_C2_UPDATE.md`** | ❌ **新增** | C2 状态更新 |

### compliance_controller 包（5月11日后修改）

| 文件 | 类型 | 说明 |
|------|------|------|
| **`AGENT_C2_VISION.md`** | 更新 | 新增 Phase 4.0 研究发现 |
| **`AGENT_L_LECTURER.md`** | 新增 | Agent-L 知识讲解员 |
| **`AGENT_O_ORCHESTRATOR.md`** | 更新 | 新增 GR00T/pi-0.5 状态 |
| **`convert_bimanual_to_lerobot.py`** | 新增 | 双臂数据转换 |
| **`diagnose_left_arm.py`** | 新增 | 左臂诊断 |
| **`diagnose_urdf_math.py`** | 新增 | URDF 数学验证 |
| **`move_to_community_pose.py`** | 新增 | pi-0.5 基线姿态 |
| **`record_bimanual_episode.py`** | 新增 | 双臂录制 |
| **`verify_joint_calibration.py`** | 新增 | 关节校准验证 |
| **`web/server.py`** | 新增 | Web GUI 后端 |
| **`web/static/app.js`** | 新增 | Web GUI 前端 |
| **`web/static/index.html`** | 新增 | Web GUI 页面 |
| **`web/static/style.css`** | 新增 | Web GUI 样式 |

### 全新的文件/目录（不在备份里）

| 位置 | 大小 | 说明 |
|------|------|------|
| `~/openpi/scripts/*openarm*` | — | 7个 pi-0.5 自定义脚本 |
| `~/openpi/scripts/fake_hw_*` | — | 2个 fake hardware 测试脚本 |
| `~/openpi/src/openpi/training/config.py` | — | OpenArm pi-0.5 训练配置 |
| `~/openpi/checkpoints/pi05_openarm/` | — | 社区 pi-0.5 checkpoint |
| `~/gr00t_checkpoints/` | — | 3个 GR00T checkpoint |
| `~/Isaac-GR00T/groot_*.py` | — | 2个 GR00T 测试脚本 |
| `~/openarm_groot_v21/` | 197MB | GR00T v2.1 格式数据集 |
| `~/lerobot_dataset/` | 15GB | LeRobot v3 格式数据集 |
| `~/.gemini/antigravity/skills/` | — | 9个 Skill Files |

---

## 3. GitHub 仓库组织建议

### 你现有的 4 个仓库

| 仓库 | 对应工作区 | 状态 |
|------|-----------|------|
| `Openarm_ROS2_Impedance_Control` | `openarm_compliance_controller` | 需要更新（5/11后有13个新/改文件） |
| `Openarm_VLA` | `openarm_vla` | 需要大量更新（17个新文件） |
| `Openarm_ROS2_Vision` | `openarm_vision` | 可能需要检查 |
| `Openarm-ROS2-robot-control` | `openarm_bringup / openarm_hardware` | 可能需要检查 |

### 我的建议：扩展现有仓库，不新建

**理由（Karpathy 原则：简洁优先）：**

你的工作本质上是 3 个互相依赖的层：

```
Openarm_ROS2_Impedance_Control  →  阻抗控制器 + teach mode + 数据采集
                                    ↓ 产出训练数据
Openarm_VLA                     →  SmolVLA + GR00T + pi-0.5 推理/训练
                                    ↓ 消费推理结果
Openarm_ROS2_Vision             →  相机 + YOLO + 手眼标定
```

**具体操作：**

#### 仓库 1：`Openarm_ROS2_Impedance_Control`（更新）
推送 5/11 后新增的 13 个文件：
- 双臂相关脚本（`record_bimanual_episode.py`, `convert_bimanual_to_lerobot.py`）
- 诊断工具（`diagnose_left_arm.py`, `verify_joint_calibration.py`）
- Web GUI（`web/` 目录）
- 更新的 Agent 文档

#### 仓库 2：`Openarm_VLA`（大更新）
推送 17 个新文件，按子目录组织：
```
Openarm_VLA/
├── openarm_vla/              # ROS 2 包（已有）
│   ├── vla_inference_node.py  # SmolVLA（已有）
│   ├── vla_bridge_node.py     # ← 新增：UDP 桥接
│   └── vla_action_executor.py # 已有
├── scripts/                   # ← 大量新增
│   ├── vla_server.py          # SmolVLA 服务器
│   ├── gr00t_inference.py     # GR00T 推理
│   ├── groot_rviz_bridge.py   # GR00T RViz 桥接
│   ├── convert_lerobot_v3_to_groot_v21.py
│   ├── diagnose_model.py
│   ├── camera_check.py
│   └── ...
├── openpi_integration/        # ← 新增目录
│   ├── fake_hw_client.py      # 从 ~/openpi/scripts/ 复制
│   ├── openarm_realrobot_inference.py
│   ├── openarm_policy_client.py
│   ├── compute_openarm_norm_stats.py
│   └── training_config_patch.py  # config.py 的 OpenArm 部分摘录
├── docs/                      # ← 新增目录
│   ├── GROOT_INFERENCE_WALKTHROUGH.md
│   ├── AGENT_C2_UPDATE.md
│   └── PI05_ZERO_SHOT_ANALYSIS.md
└── launch/
    └── display_vla.launch.py
```

#### 不需要新建仓库的原因：
- 新建仓库会增加维护负担
- SmolVLA、GR00T、pi-0.5 都是同一个 `openarm_vla` 包的不同推理后端
- 它们共享相同的 `vla_bridge_node.py`（这是统一入口）

---

## 4. 等 GR00T 训练完后再备份的内容

你说 GR00T 2000 步快训完了。训练完成后，额外需要备份：

| 内容 | 位置 | 大小（估计）| 是否上 GitHub |
|------|------|-----------|-------------|
| GR00T v3 checkpoint | RunPod 下载后本地 | ~6GB | ❌ 太大，存外部硬盘 |
| GR00T v2 checkpoint | `~/gr00t_checkpoints/checkpoint-500-v2/` | ~6GB | ❌ 太大 |
| 训练日志 | RunPod 上 | ~10MB | ✅ 放 Openarm_VLA/training_logs/ |
| 训练配置 yaml | RunPod 上 | ~5KB | ✅ 放 Openarm_VLA/configs/ |

---

## 5. 精确备份命令

### Step 1：更新 Impedance Control 仓库
```bash
# 复制新增/修改的文件到备份
rsync -avz --update \
  ~/ros2_ws/src/impedance_control/openarm_compliance_controller/ \
  "/media/user/New Volume/Openarm_Impedance Controller/openarm_compliance_controller/"
```

### Step 2：更新 VLA 仓库
```bash
# 复制整个 openarm_vla 包（17个新文件）
rsync -avz --update \
  ~/ros2_ws/src/vla/openarm_vla/ \
  "/media/user/New Volume/Openarm_Impedance Controller/openarm_vla/"

# 创建 pi-0.5 集成目录
mkdir -p "/media/user/New Volume/Openarm_Impedance Controller/openarm_vla/openpi_integration/"

# 复制 OpenPi 自定义脚本
cp ~/openpi/scripts/fake_hw_client.py \
   ~/openpi/scripts/openarm_realrobot_inference.py \
   ~/openpi/scripts/openarm_policy_client.py \
   ~/openpi/scripts/openarm_inference.py \
   ~/openpi/scripts/compute_openarm_norm_stats.py \
   ~/openpi/scripts/lerobot_record_openarm_openpi.py \
   ~/openpi/scripts/fake_hw_zeroshot_test.py \
   "/media/user/New Volume/Openarm_Impedance Controller/openarm_vla/openpi_integration/"
```

### Step 3：备份 GR00T 专属文件
```bash
# Isaac-GR00T 自定义脚本
mkdir -p "/media/user/New Volume/Openarm_Impedance Controller/openarm_vla/groot_scripts/"
cp ~/Isaac-GR00T/groot_live_test.py \
   ~/Isaac-GR00T/groot_eef_ik_test.py \
   "/media/user/New Volume/Openarm_Impedance Controller/openarm_vla/groot_scripts/"

# GR00T v2.1 数据集（小，197MB）
rsync -avz ~/openarm_groot_v21/ \
  "/media/user/New Volume/openarm_groot_v21/"
```

### Step 4：备份 Skill Files
```bash
rsync -avz ~/.gemini/antigravity/skills/ \
  "/media/user/New Volume/Openarm_Impedance Controller/skills/"
```

### Step 5：等 GR00T 训练完后（从 RunPod 下载）
```bash
# 从 RunPod 下载新 checkpoint
rsync -avz root@<RUNPOD_IP>:/workspace/gr00t_checkpoints_v3/ \
  ~/gr00t_checkpoints/v3/

# 备份到外部硬盘（太大不上 GitHub）
rsync -avz ~/gr00t_checkpoints/ \
  "/media/user/New Volume/gr00t_checkpoints/"
```

---

## 6. 总结

| 类别 | 新文件数 | 需要做的事 |
|------|---------|-----------|
| VLA 推理脚本（GR00T + SmolVLA） | 17 | 推送到 Openarm_VLA 仓库 |
| pi-0.5 集成脚本 | 7 | 复制到 Openarm_VLA/openpi_integration/ |
| Compliance controller 更新 | 13 | 推送到 Impedance_Control 仓库 |
| Skill Files | 9 | 备份到外部硬盘 + 可选推 GitHub |
| GR00T checkpoints | 3 | ❌ 太大，只存外部硬盘 |
| GR00T v2.1 数据集 | 1 | 备份到外部硬盘（197MB） |
| 训练日志/配置 | 待定 | 等训练完后收集 |
