"""OpenArm single-arm robot policy transforms for OpenPI.

Single-arm version (right arm only) with 2 cameras.
State/Action: 8-dim [J1..J7, gripper] for the model.

Note: LeRobot v3 parquet stores data in ALPHABETICAL order:
  [gripper, J1, J2, J3, J4, J5, J6, J7]
This transform reorders to/from the model's expected order:
  [J1, J2, J3, J4, J5, J6, J7, gripper]
"""

import dataclasses

import numpy as np

import openpi.models.model as _model
import openpi.transforms as transforms

# LeRobot v3 alphabetical: [grip, J1..J7] -> model: [J1..J7, grip]
_LEROBOT_TO_MODEL = [1, 2, 3, 4, 5, 6, 7, 0]
# Model: [J1..J7, grip] -> LeRobot v3 alphabetical: [grip, J1..J7]
_MODEL_TO_LEROBOT = [7, 0, 1, 2, 3, 4, 5, 6]


@dataclasses.dataclass(frozen=True)
class OpenArmSingleInputs(transforms.DataTransformFn):
    """Transform inputs from single-arm OpenArm dataset to model format.

    Handles:
    - Image repacking (2 cameras: head + wrist)
    - State reordering from LeRobot alphabetical to [J1..J7, grip]
    """

    model_type: _model.ModelType = _model.ModelType.PI05

    def __call__(self, data: dict) -> dict:
        import einops

        def convert_image(img):
            img = np.asarray(img)
            if np.issubdtype(img.dtype, np.floating):
                img = (255 * img).astype(np.uint8)
            if img.ndim == 3 and img.shape[0] in (1, 3):
                # [C, H, W] -> [H, W, C]
                return einops.rearrange(img, "c h w -> h w c")
            return img

        images = {}
        image_masks = {}

        if "head_cam" in data:
            images["base_0_rgb"] = convert_image(data["head_cam"])
            image_masks["base_0_rgb"] = np.True_
        if "wrist_cam" in data:
            images["right_wrist_0_rgb"] = convert_image(data["wrist_cam"])
            image_masks["right_wrist_0_rgb"] = np.True_

        state = data.get("state")
        if state is not None:
            state = np.asarray(state, dtype=np.float32)
            # Reorder: [grip, J1..J7] -> [J1..J7, grip]
            state = state[_LEROBOT_TO_MODEL]

        output = {"image": images, "image_mask": image_masks}
        if state is not None:
            output["state"] = state

        # Reorder actions too (they come from dataset in alphabetical order)
        if "actions" in data:
            actions = np.asarray(data["actions"], dtype=np.float32)
            if actions.ndim == 2:
                actions = actions[:, _LEROBOT_TO_MODEL]
            else:
                actions = actions[_LEROBOT_TO_MODEL]
            output["actions"] = actions

        if "prompt" in data:
            output["prompt"] = data["prompt"]

        return output


@dataclasses.dataclass(frozen=True)
class OpenArmSingleOutputs(transforms.DataTransformFn):
    """Transform model outputs back to LeRobot/robot format.

    Reorders [J1..J7, grip] -> [grip, J1..J7] for the robot.
    """

    def __call__(self, data: dict) -> dict:
        if "actions" in data:
            actions = np.asarray(data["actions"], dtype=np.float32)
            if actions.ndim == 2:
                data["actions"] = actions[:, _MODEL_TO_LEROBOT]
            else:
                data["actions"] = actions[_MODEL_TO_LEROBOT]
        return data
