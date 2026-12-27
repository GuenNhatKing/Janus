from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Protocol
from uuid import UUID

import numpy as np

from app.ai.audio.constants import (
    ASR_LANGUAGE,
    ASR_MODEL_SIZE,
    AUDIO_WAV_FILENAME,
    BLOCK_THRESHOLD,
    CHECKPOINT_PATH,
    CONTEXT_WINDOW,
    LINE_FLAG_THRESHOLD,
    MAX_SCORE,
    MERGE_GAP_MS,
    MIN_SCORE,
    MIN_WORDS,
    MODEL_VERSION,
    REVIEW_THRESHOLD,
    SCORE_BATCH_SIZE,
    TOPK,
)
from app.ai.audio.schemas import AudioModerationResult
from app.ai.audio.utils.asr import (
    ASRSegment,
    WhisperASRTranscriber,
    clean_asr_segments,
)
from app.ai.audio.utils.audio import extract_mono_16k_audio
from app.ai.audio.utils.evidence import (
    build_context_texts,
    resolve_audio_moderation_outcome,
    to_score_decimal,
)
from app.ai.audio.utils.model import load_audio_text_predictor
from app.core.enums import AIModerationCategory, AIModerationStatus
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.utils.gpu import ensure_cuda_device


class AudioTranscriber(Protocol):
    def transcribe(self, audio: np.ndarray) -> list[ASRSegment]: ...


class AudioVideoModerator:
    def __init__(
        self,
        checkpoint_path: str | Path = CHECKPOINT_PATH,
        model_version: str = MODEL_VERSION,
        review_threshold: float = REVIEW_THRESHOLD,
        block_threshold: float = BLOCK_THRESHOLD,
        line_flag_threshold: float = LINE_FLAG_THRESHOLD,
        context_window: int = CONTEXT_WINDOW,
        topk: int = TOPK,
        merge_gap_ms: int = MERGE_GAP_MS,
        min_words: int = MIN_WORDS,
        batch_size: int = SCORE_BATCH_SIZE,
        asr_model_size: str = ASR_MODEL_SIZE,
        asr_language: str = ASR_LANGUAGE,
        download_root: str | None = None,
        device: str | None = None,
        transcriber: AudioTranscriber | None = None,
    ) -> None:
        if not (MIN_SCORE <= review_threshold < block_threshold <= MAX_SCORE):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_AUDIO_THRESHOLDS.value
            )
        if not (MIN_SCORE < line_flag_threshold <= MAX_SCORE):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_AUDIO_CONFIGURATION.value
            )
        if (
            context_window <= 0
            or topk <= 0
            or merge_gap_ms < 0
            or min_words < 0
            or batch_size <= 0
            or not model_version
        ):
            raise VideoProcessingError(
                AIModerationMessage.INVALID_AUDIO_CONFIGURATION.value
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
        self.asr_model_size = asr_model_size
        self.asr_language = asr_language

        self.predictor = load_audio_text_predictor(checkpoint_path, self.device)
        self.transcriber: AudioTranscriber = transcriber or WhisperASRTranscriber(
            model_size=asr_model_size,
            language=asr_language,
            device=self.device.type,
            download_root=download_root,
        )

    def moderate(
        self,
        video_id: UUID,
        video_path: str | Path,
    ) -> AudioModerationResult:
        with tempfile.TemporaryDirectory() as tmp_dir:
            wav_path = Path(tmp_dir) / AUDIO_WAV_FILENAME
            audio = extract_mono_16k_audio(video_path, wav_path)

        if audio is None:
            return AudioModerationResult(
                video_id=video_id,
                category=AIModerationCategory.AUDIO,
                status=AIModerationStatus.ALLOW,
                max_score=to_score_decimal(MIN_SCORE),
                review_threshold=to_score_decimal(self.review_threshold),
                block_threshold=to_score_decimal(self.block_threshold),
                model_version=self.model_version,
                evidences=(),
            )

        raw_segments = self.transcriber.transcribe(audio)
        cues = clean_asr_segments(raw_segments)
        if not cues:
            return AudioModerationResult(
                video_id=video_id,
                category=AIModerationCategory.AUDIO,
                status=AIModerationStatus.ALLOW,
                max_score=to_score_decimal(MIN_SCORE),
                review_threshold=to_score_decimal(self.review_threshold),
                block_threshold=to_score_decimal(self.block_threshold),
                model_version=self.model_version,
                evidences=(),
            )

        context_texts = build_context_texts(cues, self.context_window)
        probabilities = self.predictor.predict_proba(
            context_texts,
            batch_size=self.batch_size,
        )[:, 1].tolist()

        status, score, evidences = resolve_audio_moderation_outcome(
            cues=cues,
            probabilities=probabilities,
            topk=self.topk,
            line_flag_threshold=self.line_flag_threshold,
            review_threshold=self.review_threshold,
            block_threshold=self.block_threshold,
            merge_gap_ms=self.merge_gap_ms,
            min_words=self.min_words,
        )
        return AudioModerationResult(
            video_id=video_id,
            category=AIModerationCategory.AUDIO,
            status=status,
            max_score=score,
            review_threshold=to_score_decimal(self.review_threshold),
            block_threshold=to_score_decimal(self.block_threshold),
            model_version=self.model_version,
            evidences=evidences,
        )
