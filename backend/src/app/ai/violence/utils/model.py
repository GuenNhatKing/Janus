from collections.abc import Mapping
from pathlib import Path

import torch
from torch import nn

from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


def build_slowfast_r50_violence(num_classes: int = 2) -> nn.Module:
    model = torch.hub.load(
        "facebookresearch/pytorchvideo",
        "slowfast_r50",
        pretrained=False,
    )
    in_features = model.blocks[6].proj.in_features
    model.blocks[6].proj = nn.Sequential(
        nn.Dropout(p=0.5),
        nn.Linear(in_features, num_classes),
    )
    return model


def load_slowfast_checkpoint(
    model: nn.Module,
    checkpoint_path: str | Path,
    device: torch.device,
) -> None:
    checkpoint_file = Path(checkpoint_path)
    if not checkpoint_file.is_file():
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_NOT_FOUND.value.format(
                path=checkpoint_file,
            )
        )

    try:
        checkpoint = torch.load(
            checkpoint_file,
            map_location=device,
            weights_only=False,
        )
    except TypeError:
        try:
            checkpoint = torch.load(checkpoint_file, map_location=device)
        except Exception as exc:
            raise VideoProcessingError(
                AIModerationMessage.VIOLENCE_CHECKPOINT_LOAD_FAILED.value
            ) from exc
    except Exception as exc:
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_LOAD_FAILED.value
        ) from exc

    state_dict = (
        checkpoint["model_state_dict"]
        if isinstance(checkpoint, Mapping) and "model_state_dict" in checkpoint
        else checkpoint
    )
    if not isinstance(state_dict, Mapping):
        raise VideoProcessingError(
            AIModerationMessage.INVALID_VIOLENCE_CHECKPOINT.value
        )

    try:
        model.load_state_dict(state_dict)
    except (RuntimeError, TypeError) as exc:
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_CHECKPOINT_MODEL_MISMATCH.value
        ) from exc
