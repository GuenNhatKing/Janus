from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
import numpy.typing as npt
import torch

from app.ai.nsfw.constants import (
    ASPECT_RATIO_TOLERANCE,
    ASPECT_RATIO_VALUES,
    DHASH_RESIZE_HEIGHT,
    DHASH_RESIZE_WIDTH,
    HASH_HIGH,
    HASH_LOW,
    IMAGENET_MEAN,
    IMAGENET_STD,
    PIXEL_VALUE_SCALE,
    SSIM_C1,
    SSIM_C2,
    SSIM_GAUSSIAN_KERNEL_SIZE,
    SSIM_GAUSSIAN_SIGMA,
    SSIM_THRESHOLD,
)
from app.ai.nsfw.enums import NSFWFrameFilterReason
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage

GrayImage = npt.NDArray[np.uint8]
ColorImage = npt.NDArray[np.uint8]
Hash256 = npt.NDArray[np.bool_]

_MEAN = torch.tensor(IMAGENET_MEAN, dtype=torch.float32).view(3, 1, 1)
_STD = torch.tensor(IMAGENET_STD, dtype=torch.float32).view(3, 1, 1)


class FilteredFrame(TypedDict):
    frame_idx: int
    timestamp_ms: int
    fps: float
    reason: NSFWFrameFilterReason
    tensor: torch.Tensor


def validate_aspect_ratio_key(
    width: int,
    height: int,
    tolerance: float = ASPECT_RATIO_TOLERANCE,
) -> str:
    if width <= 0 or height <= 0:
        raise VideoProcessingError(AIModerationMessage.VIDEO_DIMENSIONS_INVALID.value)

    ratio = width / height
    best_key = min(
        ASPECT_RATIO_VALUES,
        key=lambda key: (
            abs(ratio - ASPECT_RATIO_VALUES[key]) / ASPECT_RATIO_VALUES[key]
        ),
    )
    best_error = (
        abs(ratio - ASPECT_RATIO_VALUES[best_key])
        / ASPECT_RATIO_VALUES[best_key]
    )
    if best_error > tolerance:
        raise VideoProcessingError(
            AIModerationMessage.VIDEO_ASPECT_RATIO_NOT_SUPPORTED.value.format(
                width=width,
                height=height,
            )
        )
    return best_key


def frame_bgr_to_tensor(resized_bgr: ColorImage) -> torch.Tensor:
    rgb = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2RGB)
    tensor = torch.from_numpy(rgb).permute(2, 0, 1).to(dtype=torch.float32)
    tensor.div_(PIXEL_VALUE_SCALE)
    return tensor.sub_(_MEAN).div_(_STD)


def compute_dhash_256(gray_frame: GrayImage) -> Hash256:
    resized = cv2.resize(
        gray_frame,
        (DHASH_RESIZE_WIDTH, DHASH_RESIZE_HEIGHT),
        interpolation=cv2.INTER_AREA,
    )
    return resized[:, 1:] > resized[:, :-1]


def hamming_distance(hash1: Hash256, hash2: Hash256) -> int:
    return int(np.count_nonzero(hash1 != hash2))


def compute_ssim(gray1: GrayImage, gray2: GrayImage) -> float:
    image1 = gray1.astype(np.float64)
    image2 = gray2.astype(np.float64)

    mu1 = cv2.GaussianBlur(
        image1,
        (SSIM_GAUSSIAN_KERNEL_SIZE, SSIM_GAUSSIAN_KERNEL_SIZE),
        SSIM_GAUSSIAN_SIGMA,
    )
    mu2 = cv2.GaussianBlur(
        image2,
        (SSIM_GAUSSIAN_KERNEL_SIZE, SSIM_GAUSSIAN_KERNEL_SIZE),
        SSIM_GAUSSIAN_SIGMA,
    )

    mu1_sq = mu1**2
    mu2_sq = mu2**2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = (
        cv2.GaussianBlur(
            image1**2,
            (SSIM_GAUSSIAN_KERNEL_SIZE, SSIM_GAUSSIAN_KERNEL_SIZE),
            SSIM_GAUSSIAN_SIGMA,
        )
        - mu1_sq
    )
    sigma2_sq = (
        cv2.GaussianBlur(
            image2**2,
            (SSIM_GAUSSIAN_KERNEL_SIZE, SSIM_GAUSSIAN_KERNEL_SIZE),
            SSIM_GAUSSIAN_SIGMA,
        )
        - mu2_sq
    )
    sigma12 = (
        cv2.GaussianBlur(
            image1 * image2,
            (SSIM_GAUSSIAN_KERNEL_SIZE, SSIM_GAUSSIAN_KERNEL_SIZE),
            SSIM_GAUSSIAN_SIGMA,
        )
        - mu1_mu2
    )

    numerator = (2 * mu1_mu2 + SSIM_C1) * (2 * sigma12 + SSIM_C2)
    denominator = (
        (mu1_sq + mu2_sq + SSIM_C1)
        * (sigma1_sq + sigma2_sq + SSIM_C2)
    )
    return float((numerator / denominator).mean())


def stream_filtered_tensors(
    video_path: str | Path,
    target_sizes: dict[str, tuple[int, int]],
    hash_low: int = HASH_LOW,
    hash_high: int = HASH_HIGH,
    ssim_threshold: float = SSIM_THRESHOLD,
    ratio_tolerance: float = ASPECT_RATIO_TOLERANCE,
) -> Iterator[FilteredFrame]:
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise VideoProcessingError(
            AIModerationMessage.VIDEO_OPEN_FAILED.value.format(path=video_path)
        )

    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(fps) or fps <= 0:
            raise VideoProcessingError(AIModerationMessage.VIDEO_FPS_INVALID.value)

        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        ratio_key = validate_aspect_ratio_key(width, height, ratio_tolerance)
        target_height, target_width = target_sizes[ratio_key]

        last_kept_gray: GrayImage | None = None
        last_kept_hash: Hash256 | None = None
        frame_idx = 0

        while True:
            success, frame = capture.read()
            if not success:
                break

            resized_bgr = cv2.resize(
                frame,
                (target_width, target_height),
                interpolation=cv2.INTER_AREA,
            )
            gray = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2GRAY)
            current_hash = compute_dhash_256(gray)
            reason: NSFWFrameFilterReason | None = None

            if last_kept_hash is None or last_kept_gray is None:
                reason = NSFWFrameFilterReason.FIRST_FRAME
            else:
                distance = hamming_distance(last_kept_hash, current_hash)
                if distance >= hash_high:
                    reason = NSFWFrameFilterReason.HASH_HIGH
                elif (
                    distance > hash_low
                    and compute_ssim(last_kept_gray, gray) < ssim_threshold
                ):
                    reason = NSFWFrameFilterReason.SSIM_BELOW_THRESHOLD

            if reason is not None:
                last_kept_gray = gray
                last_kept_hash = current_hash
                timestamp_ms = max(0, round(frame_idx / fps * 1000))
                yield {
                    "frame_idx": frame_idx,
                    "timestamp_ms": timestamp_ms,
                    "fps": fps,
                    "reason": reason,
                    "tensor": frame_bgr_to_tensor(resized_bgr),
                }

            frame_idx += 1
    finally:
        capture.release()
