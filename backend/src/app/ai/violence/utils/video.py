from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

import cv2
import numpy as np
import numpy.typing as npt
import torch

from app.ai.violence.constants import (
    ALPHA,
    CROP_SIZE,
    IMAGENET_MEAN,
    IMAGENET_STD,
    NUM_FRAMES,
    SAMPLING_RATE,
    SHORT_SIDE,
    STRIDE_FRAMES,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage

ColorImage = npt.NDArray[np.uint8]


class VideoClip(TypedDict):
    start_time_ms: int
    end_time_ms: int
    slow: torch.Tensor
    fast: torch.Tensor


def _resize_and_center_crop(
    frame_bgr: ColorImage,
    short_side: int = SHORT_SIDE,
    crop_size: int = CROP_SIZE,
) -> ColorImage:
    height, width = frame_bgr.shape[:2]
    if height <= 0 or width <= 0:
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_VIDEO_DIMENSIONS_INVALID.value
        )

    scale = short_side / min(height, width)
    new_width = int(round(width * scale))
    new_height = int(round(height * scale))
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    resized = cv2.resize(
        frame_bgr,
        (new_width, new_height),
        interpolation=interpolation,
    )

    y_start = max(0, (new_height - crop_size) // 2)
    x_start = max(0, (new_width - crop_size) // 2)
    return resized[
        y_start : y_start + crop_size,
        x_start : x_start + crop_size,
    ]


def _pack_slowfast_clip(
    frames_rgb: list[ColorImage],
    alpha: int,
    mean: torch.Tensor,
    std: torch.Tensor,
) -> tuple[torch.Tensor, torch.Tensor]:
    frames = np.stack(frames_rgb, axis=0)
    fast = (
        torch.from_numpy(frames)
        .permute(3, 0, 1, 2)
        .to(dtype=torch.float32)
        .div_(255.0)
    )
    fast = fast.sub_(mean).div_(std)

    slow_indices = torch.linspace(
        0,
        fast.shape[1] - 1,
        steps=fast.shape[1] // alpha,
    ).long()
    slow = torch.index_select(fast, dim=1, index=slow_indices)
    return slow, fast


def stream_video_clips(
    video_path: str | Path,
    num_frames: int = NUM_FRAMES,
    sampling_rate: int = SAMPLING_RATE,
    stride_frames: int = STRIDE_FRAMES,
    alpha: int = ALPHA,
    short_side: int = SHORT_SIDE,
    crop_size: int = CROP_SIZE,
    mean: tuple[float, float, float] = IMAGENET_MEAN,
    std: tuple[float, float, float] = IMAGENET_STD,
) -> Iterator[VideoClip]:
    clip_len = num_frames * sampling_rate
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise VideoProcessingError(
            AIModerationMessage.VIOLENCE_VIDEO_OPEN_FAILED.value.format(
                path=video_path,
            )
        )

    mean_tensor = torch.tensor(mean, dtype=torch.float32).view(3, 1, 1, 1)
    std_tensor = torch.tensor(std, dtype=torch.float32).view(3, 1, 1, 1)

    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(fps) or fps <= 0:
            raise VideoProcessingError(
                AIModerationMessage.VIOLENCE_VIDEO_FPS_INVALID.value
            )

        buffer_frames: list[ColorImage] = []
        buffer_timestamps_ms: list[int] = []
        frame_idx = 0
        yielded_any = False
        new_frames_since_yield = 0

        while True:
            success, frame = capture.read()
            if not success:
                break

            cropped_bgr = _resize_and_center_crop(
                frame,
                short_side=short_side,
                crop_size=crop_size,
            )
            frame_rgb = cv2.cvtColor(cropped_bgr, cv2.COLOR_BGR2RGB)
            timestamp_ms = max(0, round(frame_idx / fps * 1000))

            buffer_frames.append(frame_rgb)
            buffer_timestamps_ms.append(timestamp_ms)
            frame_idx += 1
            new_frames_since_yield += 1

            if len(buffer_frames) == clip_len:
                sampled_frames = buffer_frames[0:clip_len:sampling_rate]
                slow, fast = _pack_slowfast_clip(
                    sampled_frames,
                    alpha,
                    mean_tensor,
                    std_tensor,
                )
                yield {
                    "start_time_ms": buffer_timestamps_ms[0],
                    "end_time_ms": buffer_timestamps_ms[-1],
                    "slow": slow,
                    "fast": fast,
                }
                yielded_any = True
                new_frames_since_yield = 0

                keep = max(0, clip_len - stride_frames)
                buffer_frames = buffer_frames[-keep:] if keep > 0 else []
                buffer_timestamps_ms = (
                    buffer_timestamps_ms[-keep:] if keep > 0 else []
                )

        if buffer_frames and (
            not yielded_any
            or new_frames_since_yield >= stride_frames // 2
        ):
            indices = np.linspace(
                0,
                len(buffer_frames) - 1,
                num_frames,
            ).round().astype(int)
            sampled_frames = [buffer_frames[index] for index in indices]
            slow, fast = _pack_slowfast_clip(
                sampled_frames,
                alpha,
                mean_tensor,
                std_tensor,
            )
            yield {
                "start_time_ms": buffer_timestamps_ms[0],
                "end_time_ms": buffer_timestamps_ms[-1],
                "slow": slow,
                "fast": fast,
            }
    finally:
        capture.release()
