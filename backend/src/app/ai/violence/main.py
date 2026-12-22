from itertools import islice
from pathlib import Path
from uuid import UUID

import torch
import torch.nn.functional as F
from torch import nn

from app.ai.violence.constants import (
    ALPHA,
    BATCH_SIZE,
    BLOCK_THRESHOLD,
    CHECKPOINT_PATH,
    CPU_DEVICE,
    CROP_SIZE,
    CUDA_DEVICE,
    IMAGENET_MEAN,
    IMAGENET_STD,
    MAX_SCORE,
    MERGE_GAP_MS,
    MIN_SCORE,
    MODEL_VERSION,
    NUM_FRAMES,
    REVIEW_THRESHOLD,
    SAMPLING_RATE,
    SHORT_SIDE,
    STRIDE_FRAMES,
)
from app.ai.violence.schemas import ViolenceModerationResult
from app.ai.violence.utils.evidence import merge_clip_evidences, to_score_decimal
from app.ai.violence.utils.model import (
    build_slowfast_r50_violence,
    load_slowfast_checkpoint,
)
from app.ai.violence.utils.video import stream_video_clips
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


class ViolenceVideoModerator:
    def __init__(
        self,
        checkpoint_path: str | Path = CHECKPOINT_PATH,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
        batch_size: int = BATCH_SIZE,
        num_frames: int = NUM_FRAMES,
        sampling_rate: int = SAMPLING_RATE,
        stride_frames: int = STRIDE_FRAMES,
        alpha: int = ALPHA,
        short_side: int = SHORT_SIDE,
        crop_size: int = CROP_SIZE,
        mean: tuple[float, float, float] = IMAGENET_MEAN,
        std: tuple[float, float, float] = IMAGENET_STD,
        merge_gap_ms: int = MERGE_GAP_MS,
        device: str | None = None,
    ) -> None:
        if not (MIN_SCORE <= review_threshold < block_threshold <= MAX_SCORE):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_VIOLENCE_THRESHOLDS.value
            )
        if batch_size <= 0:
            raise VideoProcessingError(
                AIModerationMessage.INVALID_BATCH_SIZE.value
            )
        if (
            num_frames <= 0
            or sampling_rate <= 0
            or stride_frames < 2
            or stride_frames > num_frames * sampling_rate
            or alpha <= 0
            or num_frames % alpha != 0
            or short_side < crop_size
            or crop_size <= 0
            or len(mean) != 3
            or len(std) != 3
            or any(value <= 0 for value in std)
        ):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_VIOLENCE_CLIP_CONFIGURATION.value
            )
        if merge_gap_ms <= 0:
            raise VideoProcessingError(
                AIModerationMessage.INVALID_MERGE_GAP.value
            )
        if not model_version:
            raise VideoProcessingError(
                AIModerationMessage.MODEL_VERSION_REQUIRED.value
            )

        selected_device = device or (
            CUDA_DEVICE if torch.cuda.is_available() else CPU_DEVICE
        )
        self.device = torch.device(selected_device)
        self.use_amp = self.device.type == CUDA_DEVICE
        self.model_version = model_version
        self.review_threshold = review_threshold
        self.block_threshold = block_threshold
        self.batch_size = batch_size
        self.num_frames = num_frames
        self.sampling_rate = sampling_rate
        self.stride_frames = stride_frames
        self.alpha = alpha
        self.short_side = short_side
        self.crop_size = crop_size
        self.mean = mean
        self.std = std
        self.merge_gap_ms = merge_gap_ms

        self.model: nn.Module = build_slowfast_r50_violence(num_classes=2)
        load_slowfast_checkpoint(
            self.model,
            checkpoint_path,
            self.device,
        )
        self.model.to(self.device)
        self.model.eval()

    def _resolve_status(self, max_score: float) -> AIModerationStatus:
        if max_score >= self.block_threshold:
            return AIModerationStatus.BLOCK
        if max_score >= self.review_threshold:
            return AIModerationStatus.REVIEW
        return AIModerationStatus.ALLOW

    def moderate(
        self,
        video_id: UUID,
        video_path: str | Path,
    ) -> ViolenceModerationResult:
        clip_stream = stream_video_clips(
            video_path=video_path,
            num_frames=self.num_frames,
            sampling_rate=self.sampling_rate,
            stride_frames=self.stride_frames,
            alpha=self.alpha,
            short_side=self.short_side,
            crop_size=self.crop_size,
            mean=self.mean,
            std=self.std,
        )

        max_violence_probability = MIN_SCORE
        flagged_clips: list[tuple[int, int, float]] = []
        evaluated_clips = 0

        with torch.inference_mode():
            while batch := list(islice(clip_stream, self.batch_size)):
                slow_batch = torch.stack(
                    [clip["slow"] for clip in batch]
                ).to(
                    self.device,
                    non_blocking=self.device.type == CUDA_DEVICE,
                )
                fast_batch = torch.stack(
                    [clip["fast"] for clip in batch]
                ).to(
                    self.device,
                    non_blocking=self.device.type == CUDA_DEVICE,
                )

                with torch.amp.autocast(
                    device_type=self.device.type,
                    enabled=self.use_amp,
                ):
                    logits = self.model([slow_batch, fast_batch])

                probabilities = F.softmax(logits.float(), dim=1)
                violence_probabilities = probabilities[:, 1].cpu().tolist()

                for clip, probability in zip(
                    batch,
                    violence_probabilities,
                    strict=True,
                ):
                    evaluated_clips += 1
                    max_violence_probability = max(
                        max_violence_probability,
                        probability,
                    )
                    if probability >= self.review_threshold:
                        flagged_clips.append(
                            (
                                clip["start_time_ms"],
                                clip["end_time_ms"],
                                probability,
                            )
                        )

        if evaluated_clips == 0:
            raise VideoProcessingError(
                AIModerationMessage.VIOLENCE_NO_VALID_CLIPS.value
            )

        return ViolenceModerationResult(
            video_id=video_id,
            category=AIModerationCategory.VIOLENCE,
            status=self._resolve_status(max_violence_probability),
            max_score=to_score_decimal(max_violence_probability),
            review_threshold=to_score_decimal(self.review_threshold),
            block_threshold=to_score_decimal(self.block_threshold),
            model_version=self.model_version,
            evidences=merge_clip_evidences(
                flagged_clips,
                merge_gap_ms=self.merge_gap_ms,
            ),
        )
