from itertools import islice
from pathlib import Path
from uuid import UUID

import torch
import torch.nn.functional as F

from app.ai.nsfw.constants import (
    BATCH_SIZE,
    BLOCK_THRESHOLD,
    CHECKPOINT_PATH,
    CPU_DEVICE,
    CUDA_DEVICE,
    HASH_HIGH,
    HASH_LOW,
    IMAGE_BLOCK_THRESHOLD,
    MAX_SCORE,
    MERGE_GAP_MS,
    MIN_SCORE,
    MODEL_VERSION,
    REVIEW_THRESHOLD,
    SSIM_THRESHOLD,
)
from app.ai.nsfw.schemas import NSFWImageModerationResult, NSFWModerationResult
from app.ai.nsfw.utils.evidence import merge_evidences, to_score_decimal
from app.ai.nsfw.utils.image import load_image_tensor
from app.ai.nsfw.utils.model import load_model_checkpoint
from app.ai.nsfw.utils.video import stream_filtered_tensors
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


class NSFWVideoModerator:
    def __init__(
        self,
        checkpoint_path: str | Path = CHECKPOINT_PATH,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
        image_threshold: float = IMAGE_BLOCK_THRESHOLD,
        batch_size: int = BATCH_SIZE,
        merge_gap_ms: int = MERGE_GAP_MS,
        device: str | None = None,
    ) -> None:
        if not (MIN_SCORE <= review_threshold < block_threshold <= MAX_SCORE):
            raise ValueError(AIModerationMessage.INVALID_THRESHOLDS.value)
        if not (MIN_SCORE < image_threshold <= MAX_SCORE):
            raise ValueError(AIModerationMessage.INVALID_IMAGE_THRESHOLD.value)
        if batch_size <= 0:
            raise ValueError(AIModerationMessage.INVALID_BATCH_SIZE.value)
        if merge_gap_ms <= 0:
            raise ValueError(AIModerationMessage.INVALID_MERGE_GAP.value)
        if not model_version:
            raise ValueError(AIModerationMessage.MODEL_VERSION_REQUIRED.value)

        selected_device = device or (
            CUDA_DEVICE if torch.cuda.is_available() else CPU_DEVICE
        )
        self.device = torch.device(selected_device)
        self.model_version = model_version
        self.review_threshold = review_threshold
        self.block_threshold = block_threshold
        self.image_threshold = image_threshold
        self.batch_size = batch_size
        self.merge_gap_ms = merge_gap_ms
        (
            self.model,
            self.adult_idx,
            self.target_sizes,
        ) = load_model_checkpoint(checkpoint_path, self.device)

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
    ) -> NSFWModerationResult:
        frame_stream = stream_filtered_tensors(
            video_path=video_path,
            target_sizes=self.target_sizes,
            hash_low=HASH_LOW,
            hash_high=HASH_HIGH,
            ssim_threshold=SSIM_THRESHOLD,
        )

        max_adult_probability = MIN_SCORE
        flagged_points: list[tuple[int, int, float]] = []
        video_fps: float | None = None
        evaluated_frames = 0

        with torch.inference_mode():
            while batch := list(islice(frame_stream, self.batch_size)):
                if video_fps is None:
                    video_fps = batch[0]["fps"]

                tensors = torch.stack(
                    [item["tensor"] for item in batch],
                ).to(
                    self.device,
                    non_blocking=self.device.type == CUDA_DEVICE,
                )
                probabilities = F.softmax(self.model(tensors), dim=1)
                adult_probabilities = probabilities[:, self.adult_idx].cpu().tolist()

                for item, probability in zip(batch, adult_probabilities, strict=True):
                    kept_frame_idx = evaluated_frames
                    evaluated_frames += 1
                    max_adult_probability = max(
                        max_adult_probability,
                        probability,
                    )
                    if probability >= self.review_threshold:
                        flagged_points.append(
                            (kept_frame_idx, item["timestamp_ms"], probability)
                        )

        if evaluated_frames == 0 or video_fps is None:
            raise VideoProcessingError(AIModerationMessage.NO_VALID_FRAMES.value)

        return NSFWModerationResult(
            video_id=video_id,
            category=AIModerationCategory.NSFW,
            status=self._resolve_status(max_adult_probability),
            max_score=to_score_decimal(max_adult_probability),
            review_threshold=to_score_decimal(self.review_threshold),
            block_threshold=to_score_decimal(self.block_threshold),
            model_version=self.model_version,
            evidences=merge_evidences(
                flagged_points,
                fps=video_fps,
                merge_gap_ms=self.merge_gap_ms,
            ),
        )

    def moderate_image(
        self,
        image_path: str | Path,
    ) -> NSFWImageModerationResult:
        tensor = load_image_tensor(image_path, self.target_sizes)
        batch = tensor.unsqueeze(0).to(
            self.device,
            non_blocking=self.device.type == CUDA_DEVICE,
        )
        with torch.inference_mode():
            probabilities = F.softmax(self.model(batch), dim=1)
            adult_probability = float(probabilities[0, self.adult_idx].item())

        status = (
            AIModerationStatus.BLOCK
            if adult_probability >= self.image_threshold
            else AIModerationStatus.ALLOW
        )
        return NSFWImageModerationResult(
            status=status,
            score=to_score_decimal(adult_probability),
            threshold=to_score_decimal(self.image_threshold),
            model_version=self.model_version,
        )
