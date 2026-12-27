from __future__ import annotations

from pathlib import Path
from uuid import UUID

from app.ai.audio.utils.model import load_audio_text_predictor
from app.ai.ocr.constants import (
    BLOCK_THRESHOLD,
    CONTEXT_WINDOW,
    DET_MODEL_PATH,
    FRAME_STEP,
    LINE_FLAG_THRESHOLD,
    MAX_SCORE,
    MERGE_GAP_MS,
    MIN_SCORE,
    MIN_WORDS,
    MODEL_VERSION,
    REC_DICT_PATH,
    REC_MODEL_PATH,
    REVIEW_THRESHOLD,
    SCORE_BATCH_SIZE,
    TEXT_CLASSIFIER_PATH,
    TOPK,
)
from app.ai.ocr.schemas import OCRModerationResult
from app.ai.ocr.utils.engine import OnnxPaddleOCREngine
from app.ai.ocr.utils.evidence import (
    build_context_texts,
    resolve_ocr_moderation_outcome,
    to_score_decimal,
)
from app.ai.ocr.utils.video import FrameOCREngine, extract_video_ocr_cues
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.utils.gpu import ensure_cuda_device


class OCRVideoModerator:
    def __init__(
        self,
        det_model_path: str | Path = DET_MODEL_PATH,
        rec_model_path: str | Path = REC_MODEL_PATH,
        rec_dict_path: str | Path = REC_DICT_PATH,
        text_classifier_path: str | Path = TEXT_CLASSIFIER_PATH,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
        line_flag_threshold: float = LINE_FLAG_THRESHOLD,
        context_window: int = CONTEXT_WINDOW,
        topk: int = TOPK,
        merge_gap_ms: int = MERGE_GAP_MS,
        min_words: int = MIN_WORDS,
        batch_size: int = SCORE_BATCH_SIZE,
        frame_step: int = FRAME_STEP,
        device: str | None = None,
        ocr_engine: FrameOCREngine | None = None,
    ) -> None:
        if not (MIN_SCORE <= review_threshold < block_threshold <= MAX_SCORE):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_OCR_THRESHOLDS.value
            )
        if not (MIN_SCORE < line_flag_threshold <= MAX_SCORE):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_OCR_CONFIGURATION.value
            )
        if (
            context_window <= 0
            or topk <= 0
            or merge_gap_ms < 0
            or min_words < 0
            or batch_size <= 0
            or frame_step <= 0
            or not model_version
        ):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_OCR_CONFIGURATION.value
            )

        self.device = ensure_cuda_device(device)
        self.model_version = model_version
        self.review_threshold = review_threshold
        self.block_threshold = block_threshold
        self.line_flag_threshold = line_flag_threshold
        self.context_window = context_window
        self.topk = topk
        self.merge_gap_ms = merge_gap_ms
        self.min_words = min_words
        self.batch_size = batch_size
        self.frame_step = frame_step

        self.predictor = load_audio_text_predictor(text_classifier_path, self.device)
        self.ocr_engine: FrameOCREngine = ocr_engine or OnnxPaddleOCREngine(
            det_model_path=det_model_path,
            rec_model_path=rec_model_path,
            rec_dict_path=rec_dict_path,
            device=self.device,
        )

    def moderate(
        self,
        video_id: UUID,
        video_path: str | Path,
    ) -> OCRModerationResult:
        cues = extract_video_ocr_cues(
            video_path=video_path,
            ocr_engine=self.ocr_engine,
            frame_step=self.frame_step,
        )
        if not cues:
            return OCRModerationResult(
                video_id=video_id,
                category=AIModerationCategory.OCR,
                status=AIModerationStatus.ALLOW,
                max_score=to_score_decimal(MIN_SCORE),
                review_threshold=to_score_decimal(self.review_threshold),
                block_threshold=to_score_decimal(self.block_threshold),
                model_version=self.model_version,
                evidences=(),
            )

        single_texts = [cue.text for cue in cues]
        context_texts = build_context_texts(cues, self.context_window)
        single_probs = self.predictor.predict_proba(
            single_texts,
            batch_size=self.batch_size,
        )[:, 1]
        context_probs = self.predictor.predict_proba(
            context_texts,
            batch_size=self.batch_size,
        )[:, 1]
        # Take max so 1-frame flash overlays are not diluted by safe neighbors.
        probabilities = [
            float(max(single_p, context_p))
            for single_p, context_p in zip(single_probs, context_probs, strict=True)
        ]

        status, score, evidences = resolve_ocr_moderation_outcome(
            cues=cues,
            probabilities=probabilities,
            topk=self.topk,
            line_flag_threshold=self.line_flag_threshold,
            review_threshold=self.review_threshold,
            block_threshold=self.block_threshold,
            merge_gap_ms=self.merge_gap_ms,
            min_words=self.min_words,
        )
        return OCRModerationResult(
            video_id=video_id,
            category=AIModerationCategory.OCR,
            status=status,
            max_score=score,
            review_threshold=to_score_decimal(self.review_threshold),
            block_threshold=to_score_decimal(self.block_threshold),
            model_version=self.model_version,
            evidences=evidences,
        )
