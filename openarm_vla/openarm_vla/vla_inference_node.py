#!/usr/bin/env python3
"""SmolVLA/Pi0 inference node for OpenArm.

Subscribes to camera images and language instruction, runs VLA inference,
and publishes action chunks (joint positions) for the action executor.

Supports model swapping via parameter:
  --ros-args -p policy_type:=smolvla    # ~10Hz, 1.5GB VRAM
  --ros-args -p policy_type:=pi0        # ~5Hz, 6.7GB VRAM
  --ros-args -p policy_type:=pi05       # ~3Hz, 14GB VRAM

Usage:
    ros2 run openarm_vla vla_inference_node \\
        --ros-args -p model_path:=lerobot/smolvla_base \\
                   -p dry_run:=false

Agent-C2 (Vision/VLA) — Phase 3, Task 3.3
"""

import time
import threading

import numpy as np

import rclpy
from rclpy.node import Node
from std_msgs.msg import String, Float64MultiArray
from sensor_msgs.msg import Image

try:
    from cv_bridge import CvBridge
    HAS_CV = True
except ImportError:
    HAS_CV = False


class VLAInferenceNode(Node):
    """Run VLA model inference and publish action chunks."""

    def __init__(self):
        super().__init__('vla_inference_node')

        # ── Parameters ────────────────────────────────────
        self.declare_parameter('policy_type', 'smolvla')
        self.declare_parameter('model_path', 'lerobot/smolvla_base')
        self.declare_parameter('device', 'cuda')
        self.declare_parameter('dtype', 'bfloat16')
        self.declare_parameter('inference_hz', 10.0)
        self.declare_parameter('chunk_size', 50)
        self.declare_parameter('dry_run', False)
        self.declare_parameter('side', 'right')

        self.policy_type = self.get_parameter('policy_type').value
        self.model_path = self.get_parameter('model_path').value
        self.device = self.get_parameter('device').value
        self.dtype = self.get_parameter('dtype').value
        self.inference_hz = self.get_parameter('inference_hz').value
        self.chunk_size = self.get_parameter('chunk_size').value
        self.dry_run = self.get_parameter('dry_run').value
        self.side = self.get_parameter('side').value

        # ── State ─────────────────────────────────────────
        self.latest_head_img = None
        self.latest_wrist_img = None
        self.latest_instruction = ""
        self.latest_joint_state = None
        self.model = None
        self.model_loaded = False
        self.inference_count = 0
        self._lock = threading.Lock()

        self.bridge = CvBridge() if HAS_CV else None

        # ── Subscribers ───────────────────────────────────
        self.declare_parameter('head_cam_topic', '/camera/camera/color/image_raw')
        head_topic = self.get_parameter('head_cam_topic').value
        self.head_cam_sub = self.create_subscription(
            Image, head_topic, self._head_cam_cb, 10)
        self.wrist_cam_sub = self.create_subscription(
            Image, f'/{self.side}_wrist_camera/color/image_raw',
            self._wrist_cam_cb, 10)
        self.instruction_sub = self.create_subscription(
            String, '/instruction', self._instruction_cb, 10)
        # Subscribe to joint states for observation
        from sensor_msgs.msg import JointState
        self.joint_sub = self.create_subscription(
            JointState, '/joint_states', self._joint_cb, 10)

        # ── Publishers ────────────────────────────────────
        self.action_pub = self.create_publisher(
            Float64MultiArray, '/vla/actions', 10)
        self.status_pub = self.create_publisher(
            String, '/vla/status', 10)

        # ── Model Loading ─────────────────────────────────
        self._publish_status('LOADING')
        if not self.dry_run:
            self._load_model()
        else:
            self.get_logger().info('DRY RUN mode — model not loaded')
            self.model_loaded = True

        # ── Inference Timer ───────────────────────────────
        self.inference_timer = self.create_timer(
            1.0 / self.inference_hz, self._inference_tick)

        self.get_logger().info(
            f'╔══════════════════════════════════════════════╗')
        self.get_logger().info(
            f'║       VLA Inference Node                     ║')
        self.get_logger().info(
            f'║  Policy: {self.policy_type:<35s} ║')
        self.get_logger().info(
            f'║  Model:  {self.model_path:<35s} ║')
        self.get_logger().info(
            f'║  Device: {self.device:<35s} ║')
        self.get_logger().info(
            f'║  Rate:   {self.inference_hz:.0f} Hz' +
            ' ' * (31 - len(f'{self.inference_hz:.0f}')) + '║')
        self.get_logger().info(
            f'╚══════════════════════════════════════════════╝')

    def _load_model(self):
        """Load the VLA model on GPU."""
        try:
            import torch
            self.get_logger().info(
                f'Loading {self.policy_type} from {self.model_path}...')

            if self.policy_type == 'smolvla':
                from lerobot.policies.smolvla.modeling_smolvla import SmolVLAPolicy
                from lerobot.policies.smolvla.configuration_smolvla import SmolVLAConfig

                # Load pretrained model
                config = SmolVLAConfig()
                self.model = SmolVLAPolicy.from_pretrained(self.model_path)

                if self.dtype == 'bfloat16':
                    self.model = self.model.to(dtype=torch.bfloat16)
                self.model = self.model.to(self.device)
                self.model.eval()

            elif self.policy_type == 'pi0':
                from lerobot.policies.pi0.modeling_pi0 import PI0Policy
                self.model = PI0Policy.from_pretrained(self.model_path)
                if self.dtype == 'bfloat16':
                    self.model = self.model.to(dtype=torch.bfloat16)
                self.model = self.model.to(self.device)
                self.model.eval()

            else:
                self.get_logger().error(
                    f'Unknown policy type: {self.policy_type}')
                return

            self.model_loaded = True
            self._publish_status('READY')

            # Log VRAM usage
            vram_mb = torch.cuda.memory_allocated() / 1e6
            self.get_logger().info(
                f'✅ Model loaded! VRAM: {vram_mb:.0f} MB')

        except Exception as e:
            self.get_logger().error(f'Failed to load model: {e}')
            self._publish_status(f'ERROR: {e}')

    def _head_cam_cb(self, msg):
        """Cache latest head camera image."""
        if self.bridge:
            try:
                self.latest_head_img = self.bridge.imgmsg_to_cv2(
                    msg, desired_encoding='rgb8')
            except Exception:
                pass

    def _wrist_cam_cb(self, msg):
        """Cache latest wrist camera image."""
        if self.bridge:
            try:
                self.latest_wrist_img = self.bridge.imgmsg_to_cv2(
                    msg, desired_encoding='rgb8')
            except Exception:
                pass

    def _instruction_cb(self, msg):
        """Update language instruction."""
        self.latest_instruction = msg.data
        self.get_logger().info(f'Instruction: "{msg.data}"')

    def _joint_cb(self, msg):
        """Cache latest joint state for observation."""
        # Extract right arm joints in order
        joint_names = [f'openarm_{self.side}_joint{i}' for i in range(1, 8)]
        joint_names.append(f'openarm_{self.side}_finger_joint1')

        positions = []
        for jname in joint_names:
            if jname in msg.name:
                idx = msg.name.index(jname)
                positions.append(msg.position[idx])
            else:
                positions.append(0.0)

        with self._lock:
            self.latest_joint_state = positions

    def _inference_tick(self):
        """Run one inference step."""
        if not self.model_loaded:
            return

        # Check we have observations
        if self.latest_head_img is None:
            return

        with self._lock:
            joint_state = self.latest_joint_state

        if joint_state is None:
            return

        # Gate on non-empty instruction
        if not self.latest_instruction:
            return

        t_start = time.time()

        if self.dry_run:
            # Simulate inference with current joint state (no-op actions)
            actions = [joint_state] * self.chunk_size
            time.sleep(0.05)  # Simulate ~50ms inference
        else:
            actions = self._run_inference(joint_state)

        if actions is None:
            return

        dt = time.time() - t_start
        self.inference_count += 1

        # Publish action chunk as flat array
        msg = Float64MultiArray()
        # Flatten: [chunk_size × 8] → [chunk_size * 8]
        flat = []
        for action in actions:
            flat.extend(action)
        msg.data = flat
        self.action_pub.publish(msg)

        if self.inference_count % 10 == 0:
            self.get_logger().info(
                f'Inference #{self.inference_count}: {1.0/dt:.1f} Hz, '
                f'chunk={len(actions)}')

        self._publish_status(f'RUNNING: {1.0/dt:.1f} Hz')

    def _run_inference(self, joint_state):
        """Run actual model inference.

        Returns list of action arrays (chunk_size × 8).
        """
        try:
            import torch
            from PIL import Image as PILImage

            # Prepare observation dict (model-specific)
            observation = {}

            # Convert images to PIL
            if self.latest_head_img is not None:
                head_pil = PILImage.fromarray(self.latest_head_img)
                observation['observation.images.head_cam'] = head_pil

            if self.latest_wrist_img is not None:
                wrist_pil = PILImage.fromarray(self.latest_wrist_img)
                observation['observation.images.wrist_cam'] = wrist_pil

            # Joint state as tensor
            observation['observation.state'] = torch.tensor(
                joint_state, dtype=torch.float32)

            # Language instruction
            observation['task'] = self.latest_instruction

            # Run inference
            with torch.no_grad():
                action_chunk = self.model.select_action(observation)

            # Convert to list of lists
            if isinstance(action_chunk, torch.Tensor):
                action_chunk = action_chunk.cpu().numpy()

            if action_chunk.ndim == 1:
                # Single action → wrap in list
                return [action_chunk.tolist()]
            else:
                # Chunk of actions
                return [action_chunk[i].tolist()
                        for i in range(action_chunk.shape[0])]

        except Exception as e:
            self.get_logger().error(f'Inference error: {e}')
            self._publish_status(f'ERROR: {e}')
            return None

    def _publish_status(self, status):
        """Publish status message."""
        msg = String()
        msg.data = status
        self.status_pub.publish(msg)


def main(args=None):
    rclpy.init(args=args)
    node = VLAInferenceNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        node.get_logger().info('Shutting down VLA inference node')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
