# 🧠 OpenArm VLA Fine-Tuning Pipeline

**Vision-Language-Action model training, inference, and deployment for the [OpenArm V10](https://openarm.dev) bimanual robot.**

[![ROS 2](https://img.shields.io/badge/ROS%202-Humble-blue)](https://docs.ros.org/en/humble/)
[![Models](https://img.shields.io/badge/Models-SmolVLA%20|%20pi--0.5%20|%20GR00T-orange)]()

---

## Supported Models

| Model | Params | Single Arm | Bimanual | Status |
|-------|--------|-----------|----------|--------|
| SmolVLA | 450M | ✅ | ❌ | Data collection ready |
| π₀.₅ (pi-0.5) | 3B | ✅ | ✅ | Community checkpoint + custom config |
| GR00T N1.7 | 3B | ✅ | ❌ | Fine-tuning validated |

## Repository Structure

```
Openarm_VLA_FineTune/
├── openarm_vla/                    ← ROS 2 VLA package
│   ├── scripts/                    ← Inference, conversion, diagnostics
│   │   ├── vla_server.py           ← SmolVLA inference server (conda)
│   │   ├── gr00t_inference.py      ← GR00T N1.7 inference (conda)
│   │   ├── groot_rviz_bridge.py    ← GR00T → RViz bridge
│   │   ├── convert_lerobot_v3_to_groot_v21.py ← Dataset conversion
│   │   └── ...
│   ├── openarm_vla/                ← ROS 2 nodes
│   │   ├── vla_bridge_node.py      ← UDP bridge (conda ↔ ROS 2)
│   │   └── vla_inference_node.py   ← SmolVLA ROS node
│   ├── openpi_integration/         ← π₀.₅ custom code
│   │   ├── policies/
│   │   │   ├── openarm_policy.py        ← Bimanual joint transforms (16-DOF, pass-through)
│   │   │   └── openarm_single_policy.py ← Single-arm transforms (8-DOF, reorders joints)
│   │   ├── config_openarm_section.py   ← Training configs (merge into config.py)
│   │   ├── norm_stats/                 ← Community checkpoint normalization
│   │   └── fake_hw_client.py           ← RViz simulation client
│   ├── groot_scripts/              ← GR00T N1.7 custom scripts
│   └── documents/                  ← Technical reports & analysis
│
├── bimanual_control/               ← Bimanual arm control GUI
├── openarm_vla_mock/               ← VLA mock inference node
├── training_data/                  ← LeRobot dataset sample
├── skills/                         ← AI Agent Skill Files
├── QUICK_START.md                  ← Setup guide from scratch
└── README.md                       ← This file
```

## Quick Links

- **Setup from scratch:** [QUICK_START.md](QUICK_START.md)
- **GR00T deployment guide:** [GROOT_INFERENCE_WALKTHROUGH.md](openarm_vla/GROOT_INFERENCE_WALKTHROUGH.md)
- **Data recording guide:** [training_data_recording.md](openarm_vla/training_data_recording.md)
- **Hardware test plan:** [VLA_TEST.md](openarm_vla/VLA_TEST.md)

## Key Dependencies

| Dependency | Purpose | Install |
|------------|---------|---------|
| [OpenPi](https://github.com/Physical-Intelligence/openpi) | π₀.₅ training & inference | See QUICK_START.md |
| [Isaac-GR00T](https://github.com/NVIDIA/Isaac-GR00T) | GR00T N1.7 fine-tuning | See QUICK_START.md |
| [LeRobot](https://github.com/huggingface/lerobot) | Dataset format & SmolVLA | `pip install lerobot` |
| [Impedance Controller](https://github.com/Sazabi06/Openarm_ROS2_Impedance_Control) | Teach mode for data collection | Separate repo |

## ⚠️ Known Pitfalls

1. **Joint ordering** — ROS 2 publishes alphabetically, models expect J1-J7 order. Always match by name, not index. See `openarm_vla/openpi_integration/policies/` for the correct transforms.
2. **Zero-shot doesn't work** — Community checkpoints were trained in simulation. Fine-tuning with real-robot data is required.
3. **Vision backbone** — Set `tune_visual: true` when fine-tuning GR00T N1.7. Freezing it wastes training compute.

---

*Related repos: [Impedance Control](https://github.com/Sazabi06/Openarm_ROS2_Impedance_Control) | [Vision](https://github.com/Sazabi06/Openarm_ROS2_Vision) | [Robot Control](https://github.com/Sazabi06/Openarm-ROS2-robot-control)*
