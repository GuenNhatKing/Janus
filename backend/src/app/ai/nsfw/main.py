from itertools import islice
from pathlib import Path
from uuid import UUID

import torch
import torch.nn.functional as F

from app.ai.nsfw.constants import (
    BATCH_SIZE,
    BLOCK_THRESHOLD,
    CHECKPOINT_PATH,
    HASH_HIGH,
    HASH_LOW,
    MERGE_GAP_MS,
    MODEL_VERSION,
    REVIEW_THRESHOLD,
    SSIM_THRESHOLD,
)
from app.ai.nsfw.schemas import NSFWModerationResult
from app.ai.nsfw.utils.evidence import merge_evidences, to_score_decimal
from app.ai.nsfw.utils.model import ResNet50FCN, load_model_checkpoint
from app.ai.nsfw.utils.video import stream_filtered_tensors
from app.core.enums import AIModerationCategory, AIModerationStatus


class NSFWVideoModerator:
    def __init__(
        self,
        checkpoint_path: str | Path = CHECKPOINT_PATH,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
        batch_size: int = BATCH_SIZE,
        merge_gap_ms: int = MERGE_GAP_MS,
        device: str | None = None,
    ) -> None:
        if not (0.0 <= review_threshold < block_threshold <= 1.0):
            raise ValueError(
                "Yêu cầu 0.0 <= review_threshold < block_threshold <= 1.0"
            )
        if batch_size <= 0:
            raise ValueError("batch_size phải lớn hơn 0")
        if merge_gap_ms <= 0:
            raise ValueError("merge_gap_ms phải lớn hơn 0")
        if not model_version:
            raise ValueError("model_version không được để trống")

        self.device = torch.device(
            device or ("cuda" if torch.cuda.is_available() else "cpu")
        )
        self.model_version = model_version
        self.review_threshold = review_threshold
        self.block_threshold = block_threshold
        self.batch_size = batch_size
        self.merge_gap_ms = merge_gap_ms
        self.model, self.adult_idx, self.target_sizes = load_model_checkpoint(
            checkpoint_path,
            self.device,
        )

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
        stream = stream_filtered_tensors(
            video_path=str(video_path),
            target_sizes=self.target_sizes,
            hash_low=HASH_LOW,
            hash_high=HASH_HIGH,
            ssim_threshold=SSIM_THRESHOLD,
        )

        max_adult_probability = 0.0
        flagged_points: list[tuple[int, float]] = []
        evaluated_frames = 0

        with torch.inference_mode():
            while batch := list(islice(stream, self.batch_size)):
                tensors = torch.stack(
                    [item["tensor"] for item in batch]
                ).to(
                    self.device,
                    non_blocking=self.device.type == "cuda",
                )
                probabilities = F.softmax(self.model(tensors), dim=1)
                adult_probabilities = probabilities[:, self.adult_idx].cpu().tolist()

                for item, probability in zip(
                    batch,
                    adult_probabilities,
                    strict=True,
                ):
                    evaluated_frames += 1
                    max_adult_probability = max(
                        max_adult_probability,
                        probability,
                    )
                    if probability >= self.review_threshold:
                        flagged_points.append((item["timestamp_ms"], probability))

        if evaluated_frames == 0:
            raise ValueError("Video không có frame hợp lệ để NSFW inference")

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
                merge_gap_ms=self.merge_gap_ms,
            ),
        )
