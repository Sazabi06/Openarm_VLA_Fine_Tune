# GitHub 备份方案

## 分析结果

### 现有三个 Repo

| Repo | 内容 | 状态 |
|------|------|------|
| `Openarm_ROS2_Impedance_Control` | 阻抗控制器 + 硬件控制 + 扭矩观测器 | ⚠️ 已过时 — 缺少大量新文件 |
| `Openarm_ROS2_Vision` | 视觉管线 (D435i, YOLO, 深度) | ❓ 需确认是否已同步 |
| `Openarm-ROS2-robot-control` | 机器人基础控制 | ❓ 需确认 |

### 当前代码 vs 已上传代码的差异

**impedance_control 包（变化最大）：**

| 类别 | 旧版本 (Downloads/) | 新版本 (ros2_ws/) | 新增内容 |
|------|---------------------|-------------------|----------|
| 文档 | 5 个 .md | **15 个 .md** | +10 个（teach mode, 力估计, 测试, agent通信等） |
| 脚本 | 2 个 .py | **14 个 .py** | +12 个（record, replay, convert, teach, GUI 等） |
| 配置 | 1 个 .yaml | **2 个 .yaml** | +1 个 sim config |
| C++ 源码 | 相同 | 相同 | 0（核心控制器未变） |
| CMakeLists | 已修改 | 已更新 | 新 install 规则 |

**全新的 VLA 包：**
- `openarm_vla/` — 完整的 ROS 2 Python 包
  - `vla_inference_node.py`, `vla_action_executor.py`
  - `VLA_TEST.md`, `training_data_recording.md`
  - `config/smolvla_config.yaml`

### 50 集录制数据

| 数据 | 路径 | 大小 |
|------|------|------|
| 原始录制 (50 episodes × 图片) | `~/lerobot_data/` | **25 GB** ⚠️ |
| 转换后 LeRobot 格式 (parquet) | `~/lerobot_dataset/` | **1.8 MB** ✅ |

---

## 🟢 推荐方案：扩展现有 Impedance Control Repo

### 为什么不创建新 Repo？

1. **阻抗控制器是核心** — 所有新功能（teach mode, data collection, VLA）都围绕它构建
2. **脚本在同一个包里** — record_episode.py, replay_episode.py 等都在 `openarm_compliance_controller/scripts/`
3. **Agent 文档在一起** — 所有 AGENT_*.md 都在同一个包
4. **保持项目连贯性** — 在同一个 repo 看到从 Phase 1 到 Phase 3 的完整演进

### Repo 新结构（建议）

```
Openarm_ROS2_Impedance_Control/           ← 现有 repo
├── README.md                              ← 更新
├── openarm_compliance_controller/         ← 更新（大量新文件）
│   ├── src/                               ← C++ 源码（基本不变）
│   ├── include/                           ← 头文件（不变）
│   ├── config/                            ← +1 sim yaml
│   ├── launch/                            ← 不变
│   ├── scripts/                           ← +12 新脚本
│   ├── AGENT_*.md                         ← 项目管理文档
│   ├── Enable_Teaching_Biarm.md           ← 新
│   ├── PHASE3_INTEGRATION_TEST.md         ← 新
│   ├── ... (其他新 .md)
│   ├── CMakeLists.txt                     ← 更新
│   └── package.xml
├── openarm_vla/                           ← 【全新】VLA 推理包
│   ├── openarm_vla/
│   │   ├── vla_inference_node.py
│   │   └── vla_action_executor.py
│   ├── config/smolvla_config.yaml
│   ├── VLA_TEST.md
│   ├── training_data_recording.md
│   ├── setup.py, setup.cfg, package.xml
│   └── resource/
├── openarm_hw_control/                    ← 保持不变
├── openarm_torque_observer/               ← 保持不变
├── patches/                               ← 保持不变
├── training_data/                         ← 【全新】录制数据
│   ├── lerobot_dataset/                   ← 1.8 MB（parquet 格式，git 友好）
│   └── README.md                          ← 说明原始数据太大不上传
└── .gitignore                             ← 排除 __pycache__, 原始图片等
```

### ⚠️ 数据处理策略

| 数据 | 大小 | 上传到 GitHub？ | 处理方式 |
|------|------|----------------|----------|
| `lerobot_dataset/` (parquet) | 1.8 MB | ✅ 是 | 直接放入 `training_data/` |
| `lerobot_data/` (原始图片) | 25 GB | ❌ 否 | 太大！用外部存储 |

> [!WARNING]
> **GitHub 单文件上限 100MB，repo 建议上限 1GB。**
> 25GB 的原始图片数据绝对不能直接 push。
>
> 建议：
> 1. 转换后的 parquet 数据（1.8MB）上传到 GitHub ✅
> 2. 原始图片数据用 **Google Drive / Hugging Face Datasets** 备份
> 3. 在 `training_data/README.md` 中注明下载链接

---

## 执行步骤

```bash
# 1. 复制更新后的 compliance controller（覆盖旧文件）
# 2. 复制全新的 openarm_vla 包
# 3. 复制 LeRobot parquet 数据集
# 4. 更新 .gitignore
# 5. 更新 README.md
```

具体的文件复制命令会在你确认方案后执行。
