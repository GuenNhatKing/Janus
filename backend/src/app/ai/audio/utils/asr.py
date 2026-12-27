from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from app.ai.audio.constants import (
    ASR_BEAM_SIZE,
    ASR_COMPUTE_TYPE_CPU,
    ASR_COMPUTE_TYPE_CUDA,
    ASR_LANGUAGE,
    ASR_MIN_SILENCE_DURATION_MS,
    ASR_MODEL_SIZE,
    ASR_REPEAT_LIMIT,
    ASR_SPEECH_PAD_MS,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.utils.gpu import preload_nvidia_cuda_libs

HALLUCINATION_PATTERN = re.compile(
    r"(ghiền mì gõ|subscribe cho kênh|đăng ký kênh|"
    r"đừng quên (like|đăng ký)|"
    r"cảm ơn (các bạn|quý vị) đã (xem|theo dõi)|"
    r"hẹn gặp lại các bạn trong|thanks for watching)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ASRSegment:
    start: float
    end: float
    text: str
    no_speech_prob: float
    avg_logprob: float


@dataclass(frozen=True, slots=True)
class CleanedCue:
    start: float
    end: float
    text: str


class WhisperASRTranscriber:
    def __init__(
        self,
        *,
        model_size: str = ASR_MODEL_SIZE,
        language: str = ASR_LANGUAGE,
        device: str = "cuda",
        compute_type: str | None = None,
        beam_size: int = ASR_BEAM_SIZE,
        use_vad: bool = True,
        download_root: str | None = None,
    ) -> None:
        self.model_size = model_size
        self.language = language
        self.device = device
        self.compute_type = compute_type or (
            ASR_COMPUTE_TYPE_CUDA if device == "cuda" else ASR_COMPUTE_TYPE_CPU
        )
        self.beam_size = beam_size
        self.use_vad = use_vad

        if self.device == "cuda":
            preload_nvidia_cuda_libs()

        try:
            from faster_whisper import WhisperModel

            kwargs: dict[str, object] = {
                "device": self.device,
                "compute_type": self.compute_type,
            }
            if download_root:
                kwargs["download_root"] = download_root
            self.model = WhisperModel(self.model_size, **kwargs)
        except Exception as exc:
            raise VideoProcessingError(
                AIModerationMessage.AUDIO_ASR_INIT_FAILED.value
            ) from exc

    def transcribe(self, audio: np.ndarray) -> list[ASRSegment]:
        # Pass float32 ndarray directly to bypass PyAV metadata_errors incompatibility.
        segments, _ = self.model.transcribe(
            audio,
            language=self.language,
            beam_size=self.beam_size,
            vad_filter=self.use_vad,
            vad_parameters={
                "min_silence_duration_ms": ASR_MIN_SILENCE_DURATION_MS,
                "speech_pad_ms": ASR_SPEECH_PAD_MS,
            },
            condition_on_previous_text=False,
        )
        return [
            ASRSegment(
                start=float(segment.start),
                end=float(segment.end),
                text=segment.text.strip(),
                no_speech_prob=float(segment.no_speech_prob),
                avg_logprob=float(segment.avg_logprob),
            )
            for segment in segments
        ]


def clean_asr_segments(
    segments: Sequence[ASRSegment],
    repeat_limit: int = ASR_REPEAT_LIMIT,
) -> list[CleanedCue]:
    kept: list[CleanedCue] = []
    last_key: str | None = None
    repeat_count = 0

    for segment in segments:
        text = re.sub(r"\s+", " ", segment.text).strip()
        key = re.sub(r"\W+", "", text.lower())
        if not key:
            continue
        if segment.no_speech_prob > 0.6 and segment.avg_logprob < -1.0:
            continue
        if HALLUCINATION_PATTERN.search(text) and (
            segment.no_speech_prob > 0.3 or segment.avg_logprob < -0.8
        ):
            continue

        repeat_count = repeat_count + 1 if key == last_key else 1
        last_key = key
        if repeat_count > repeat_limit:
            continue

        kept.append(
            CleanedCue(
                start=max(0.0, float(segment.start)),
                end=max(0.0, float(segment.end)),
                text=text,
            )
        )

    return kept
