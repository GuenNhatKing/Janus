from pathlib import Path

import cv2
import numpy as np
import torch

from app.ai.nsfw.constants import ASPECT_RATIO_VALUES
from app.ai.nsfw.utils.video import frame_bgr_to_tensor
from app.core.exceptions import InvalidImageError
from app.core.messages import AIModerationMessage


def select_nearest_aspect_ratio_key(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        raise InvalidImageError(AIModerationMessage.IMAGE_DECODE_FAILED.value)

    ratio = width / height
    return min(
        ASPECT_RATIO_VALUES,
        key=lambda key: (
            abs(ratio - ASPECT_RATIO_VALUES[key]) / ASPECT_RATIO_VALUES[key]
        ),
    )


def load_image_tensor(
    image_path: str | Path,
    target_sizes: dict[str, tuple[int, int]],
) -> torch.Tensor:
    path = Path(image_path)
    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        raise InvalidImageError(
            AIModerationMessage.IMAGE_DECODE_FAILED.value
        ) from exc

    if not raw_bytes:
        raise InvalidImageError(AIModerationMessage.IMAGE_DECODE_FAILED.value)

    buffer = np.frombuffer(raw_bytes, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise InvalidImageError(AIModerationMessage.IMAGE_DECODE_FAILED.value)

    height, width = image.shape[:2]
    ratio_key = select_nearest_aspect_ratio_key(width, height)
    target_height, target_width = target_sizes[ratio_key]
    resized_bgr = cv2.resize(
        image,
        (target_width, target_height),
        interpolation=cv2.INTER_AREA,
    )
    return frame_bgr_to_tensor(resized_bgr)
