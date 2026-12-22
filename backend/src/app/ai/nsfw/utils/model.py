from collections.abc import Mapping
from pathlib import Path

import torch
import torch.nn.functional as F
from torch import nn
from torchvision.models import resnet50

from app.ai.nsfw.constants import (
    CLASSIFIER_KERNEL_SIZE,
    RESNET50_FEATURE_CHANNELS,
    TARGET_SIZES,
)
from app.ai.nsfw.enums import NSFWModelClass
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


class ResNet50FCN(nn.Module):
    def __init__(self, num_classes: int) -> None:
        super().__init__()
        backbone = resnet50(weights=None)

        self.conv1 = backbone.conv1
        self.bn1 = backbone.bn1
        self.relu = backbone.relu
        self.maxpool = backbone.maxpool
        self.layer1 = backbone.layer1
        self.layer2 = backbone.layer2
        self.layer3 = backbone.layer3
        self.layer4 = backbone.layer4
        self.classifier = nn.Conv2d(
            in_channels=RESNET50_FEATURE_CHANNELS,
            out_channels=num_classes,
            kernel_size=CLASSIFIER_KERNEL_SIZE,
            stride=1,
            padding=0,
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv1(x)
        x = self.bn1(x)
        x = self.relu(x)
        x = self.maxpool(x)
        x = self.layer1(x)
        x = self.layer2(x)
        x = self.layer3(x)
        x = self.layer4(x)
        x = self.classifier(x)
        x = F.adaptive_avg_pool2d(x, output_size=1)
        return torch.flatten(x, start_dim=1)


def _load_target_sizes(metadata: object) -> dict[str, tuple[int, int]]:
    if metadata is None:
        return TARGET_SIZES.copy()
    if not isinstance(metadata, Mapping):
        raise VideoProcessingError(AIModerationMessage.INVALID_TARGET_SIZES.value)

    target_sizes = TARGET_SIZES.copy()
    for ratio, size in metadata.items():
        if (
            not isinstance(ratio, str)
            or ratio not in TARGET_SIZES
            or not isinstance(size, (tuple, list))
            or len(size) != 2
        ):
            raise VideoProcessingError(AIModerationMessage.INVALID_TARGET_SIZES.value)

        height, width = size
        if (
            not isinstance(height, int)
            or isinstance(height, bool)
            or not isinstance(width, int)
            or isinstance(width, bool)
            or height <= 0
            or width <= 0
        ):
            raise VideoProcessingError(AIModerationMessage.INVALID_TARGET_SIZES.value)

        target_sizes[ratio] = (height, width)

    return target_sizes


def load_model_checkpoint(
    checkpoint_path: str | Path,
    device: torch.device,
) -> tuple[ResNet50FCN, int, dict[str, tuple[int, int]]]:
    checkpoint_file = Path(checkpoint_path)
    if not checkpoint_file.is_file():
        raise VideoProcessingError(
            AIModerationMessage.CHECKPOINT_NOT_FOUND.value.format(
                path=checkpoint_file,
            )
        )

    try:
        checkpoint = torch.load(
            checkpoint_file,
            map_location=device,
            weights_only=False,
        )
    except Exception as exc:
        raise VideoProcessingError(
            AIModerationMessage.CHECKPOINT_LOAD_FAILED.value
        ) from exc

    if not isinstance(checkpoint, Mapping):
        raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    required_keys = {"model_state_dict", "classes", "class_to_idx"}
    if not required_keys.issubset(checkpoint):
        raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    classes = checkpoint["classes"]
    class_to_idx = checkpoint["class_to_idx"]
    if (
        not isinstance(classes, list)
        or not classes
        or not all(isinstance(class_name, str) for class_name in classes)
        or len(classes) != len(set(classes))
        or not isinstance(class_to_idx, Mapping)
        or set(class_to_idx) != set(classes)
    ):
        raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    for class_name, index in class_to_idx.items():
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 0
            or index >= len(classes)
            or classes[index] != class_name
        ):
            raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    adult_class = NSFWModelClass.ADULT.value
    normal_class = NSFWModelClass.NORMAL.value
    if adult_class not in class_to_idx or normal_class not in class_to_idx:
        raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    model_state_dict = checkpoint["model_state_dict"]
    if not isinstance(model_state_dict, Mapping):
        raise VideoProcessingError(AIModerationMessage.INVALID_CHECKPOINT.value)

    model = ResNet50FCN(num_classes=len(classes))
    try:
        model.load_state_dict(model_state_dict)
    except RuntimeError as exc:
        raise VideoProcessingError(
            AIModerationMessage.CHECKPOINT_MODEL_MISMATCH.value
        ) from exc

    model.to(device)
    model.eval()

    return (
        model,
        class_to_idx[adult_class],
        _load_target_sizes(checkpoint.get("target_sizes")),
    )
