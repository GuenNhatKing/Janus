from collections.abc import Iterator
from typing import Literal, TypedDict

import cv2
import numpy as np
import numpy.typing as npt
import torch

from app.ai.nsfw.constants import (
    ASPECT_RATIO_TOLERANCE,
    HASH_HIGH,
    HASH_LOW,
    IMAGENET_MEAN,
    IMAGENET_STD,
    SSIM_THRESHOLD,
    TARGET_SIZES,
)

GrayImage = npt.NDArray[np.uint8]
ColorImage = npt.NDArray[np.uint8]
Hash256 = npt.NDArray[np.bool_]

_MEAN = torch.tensor(IMAGENET_MEAN, dtype=torch.float32).view(3, 1, 1)
_STD = torch.tensor(IMAGENET_STD, dtype=torch.float32).view(3, 1, 1)


class FilteredFrame(TypedDict):
    frame_idx: int
    timestamp_ms: int
    reason: Literal["first_frame", "hash_high", "ssim_below_thresh"]
    tensor: torch.Tensor


def validate_aspect_ratio_key(
    width: int,
    height: int,
    tolerance: float = ASPECT_RATIO_TOLERANCE,
) -> str:
    if width <= 0 or height <= 0:
        raise ValueError(f"Kích thước video không hợp lệ: {width}x{height}")

    ratio = width / height
    target_ratios = {
        "9:16": 9 / 16,
        "1:1": 1.0,
        "16:9": 16 / 9,
    }
    best_key = min(
        target_ratios,
        key=lambda key: abs(ratio - target_ratios[key]) / target_ratios[key],
    )
    best_error = abs(ratio - target_ratios[best_key]) / target_ratios[best_key]
    if best_error > tolerance:
        raise ValueError(
            f"Tỷ lệ khung hình không hợp lệ: {width}x{height} "
            f"(ratio={ratio:.4f}). Chỉ chấp nhận 9:16, 1:1 hoặc 16:9 "
            f"(sai số tối đa {tolerance * 100:.1f}%)."
        )
    return best_key


def frame_bgr_to_tensor(resized_bgr: ColorImage) -> torch.Tensor:
    rgb = cv2.cvtColor(resized_bgr, cv2.COLOR_BGR2RGB)
    tensor = torch.from_numpy(rgb).permute(2, 0, 1).to(dtype=torch.float32)
    tensor.div_(255.0)
    return tensor.sub_(_MEAN).div_(_STD)


def compute_dhash_256(gray_frame: GrayImage) -> Hash256:
    resized = cv2.resize(gray_frame, (17, 16), interpolation=cv2.INTER_AREA)
    return resized[:, 1:] > resized[:, :-1]


def hamming_distance(hash1: Hash256, hash2: Hash256) -> int:
    return int(np.count_nonzero(hash1 != hash2))


def compute_ssim(gray1: GrayImage, gray2: GrayImage) -> float:
    image1 = gray1.astype(np.float64)
    image2 = gray2.astype(np.float64)

    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2

    mu1 = cv2.GaussianBlur(image1, (11, 11), 1.5)
    mu2 = cv2.GaussianBlur(image2, (11, 11), 1.5)

    mu1_sq = mu1**2
    mu2_sq = mu2**2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = cv2.GaussianBlur(image1**2, (11, 11), 1.5) - mu1_sq
    sigma2_sq = cv2.GaussianBlur(image2**2, (11, 11), 1.5) - mu2_sq
    sigma12 = cv2.GaussianBlur(image1 * image2, (11, 11), 1.5) - mu1_mu2

    numerator = (2 * mu1_mu2 + c1) * (2 * sigma12 + c2)
    denominator = (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    return float((numerator / denominator).mean())


def stream_filtered_tensors(
    video_path: str,
    target_sizes: dict[str, tuple[int, int]] | None = None,
    hash_low: int = HASH_LOW,
    hash_high: int = HASH_HIGH,
    ssim_threshold: float = SSIM_THRESHOLD,
    ratio_tolerance: float = ASPECT_RATIO_TOLERANCE,
) -> Iterator[FilteredFrame]:
    sizes = target_sizes or TARGET_SIZES
    capture = cv2.VideoCapture(video_path)
    if not capture.isOpened():
        capture.release()
        raise FileNotFoundError(f"Không thể mở video: {video_path}")

    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        ratio_key = validate_aspect_ratio_key(width, height, ratio_tolerance)
        target_height, target_width = sizes[ratio_key]

        last_kept_gray: GrayImage | None = None
        last_kept_hash: Hash256 | None = None
        frame_idx = 0

        while True:
            success, frame = capture.read()
            if not success:
                break

            small_bgr = cv2.resize(
                frame,
                (target_width, target_height),
                interpolation=cv2.INTER_AREA,
            )
            gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)
            current_hash = compute_dhash_256(gray)

            reason: Literal[
                "first_frame",
                "hash_high",
                "ssim_below_thresh",
            ] | None = None

            if last_kept_hash is None or last_kept_gray is None:
                reason = "first_frame"
            else:
                distance = hamming_distance(last_kept_hash, current_hash)
                if distance >= hash_high:
                    reason = "hash_high"
                elif (
                    distance > hash_low
                    and compute_ssim(last_kept_gray, gray) < ssim_threshold
                ):
                    reason = "ssim_below_thresh"

            if reason is not None:
                last_kept_gray = gray
                last_kept_hash = current_hash
                if fps > 0:
                    timestamp_ms = max(0, round(frame_idx / fps * 1000))
                else:
                    timestamp_ms = max(
                        0,
                        round(capture.get(cv2.CAP_PROP_POS_MSEC)),
                    )
                yield {
                    "frame_idx": frame_idx,
                    "timestamp_ms": timestamp_ms,
                    "reason": reason,
                    "tensor": frame_bgr_to_tensor(small_bgr),
                }

            frame_idx += 1
    finally:
        capture.release()
