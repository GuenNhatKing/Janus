from pathlib import Path
from typing import Any

import torch
import torch.nn.functional as F
from torch import nn
from torchvision.models import resnet50

from app.ai.nsfw.constants import TARGET_SIZES
from app.ai.nsfw.enums import NSFWModelClass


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
            in_channels=2048,
            out_channels=num_classes,
            kernel_size=1,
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


def _load_target_sizes(metadata: Any) -> dict[str, tuple[int, int]]:
    if metadata is None:
        return TARGET_SIZES.copy()
    if not isinstance(metadata, dict):
        raise ValueError("Checkpoint target_sizes phải là dict")

    target_sizes = TARGET_SIZES.copy()
    for ratio, size in metadata.items():
        if ratio not in TARGET_SIZES:
            raise ValueError(f"Tỷ lệ khung hình không được hỗ trợ trong checkpoint: {ratio}")
        if not isinstance(size, (tuple, list)) or len(size) != 2:
            raise ValueError(f"target_sizes[{ratio!r}] phải gồm (height, width)")
        height, width = size
        if (
            not isinstance(height, int)
            or isinstance(height, bool)
            or not isinstance(width, int)
            or isinstance(width, bool)
            or height <= 0
            or width <= 0
        ):
            raise ValueError(f"Kích thước target không hợp lệ cho tỷ lệ {ratio}")
        target_sizes[ratio] = (height, width)

    return target_sizes


def load_model_checkpoint(
    checkpoint_path: str | Path,
    device: torch.device,
) -> tuple[ResNet50FCN, int, dict[str, tuple[int, int]]]:
    checkpoint_file = Path(checkpoint_path)
    if not checkpoint_file.is_file():
        raise FileNotFoundError(f"Không tìm thấy NSFW checkpoint: {checkpoint_file}")

    checkpoint = torch.load(
        str(checkpoint_file),
        map_location=device,
        weights_only=False,
    )
    if not isinstance(checkpoint, dict):
        raise ValueError("NSFW checkpoint phải là một dict")

    required_keys = {"model_state_dict", "classes", "class_to_idx"}
    missing_keys = required_keys.difference(checkpoint)
    if missing_keys:
        raise ValueError(
            f"NSFW checkpoint thiếu metadata: {', '.join(sorted(missing_keys))}"
        )

    classes = checkpoint["classes"]
    class_to_idx = checkpoint["class_to_idx"]
    if (
        not isinstance(classes, list)
        or not classes
        or not all(isinstance(name, str) for name in classes)
    ):
        raise ValueError("Checkpoint classes phải là list[str]")
    if not isinstance(class_to_idx, dict) or set(class_to_idx) != set(classes):
        raise ValueError("Checkpoint class_to_idx không khớp với classes")

    for class_name, index in class_to_idx.items():
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 0
            or index >= len(classes)
            or classes[index] != class_name
        ):
            raise ValueError("Checkpoint class_to_idx có index không hợp lệ")

    adult_class = NSFWModelClass.ADULT.value
    normal_class = NSFWModelClass.NORMAL.value
    if adult_class not in class_to_idx or normal_class not in class_to_idx:
        raise ValueError("Checkpoint phải có cả lớp adult và normal")

    model_state_dict = checkpoint["model_state_dict"]
    if not isinstance(model_state_dict, dict):
        raise ValueError("Checkpoint model_state_dict không hợp lệ")

    model = ResNet50FCN(num_classes=len(classes))
    model.load_state_dict(model_state_dict)
    model.to(device)
    model.eval()

    return (
        model,
        class_to_idx[adult_class],
        _load_target_sizes(checkpoint.get("target_sizes")),
    )
