from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from app.ai.audio.constants import AUDIO_SAMPLE_RATE
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage


def probe_has_audio_stream(video_path: str | Path) -> bool:
    path = Path(video_path)
    if not path.is_file():
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_VIDEO_OPEN_FAILED.value.format(path=path)
        )

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_VIDEO_OPEN_FAILED.value.format(path=path)
        )

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise VideoProcessingError(
            AIModerationMessage.AUDIO_VIDEO_OPEN_FAILED.value.format(path=path)
        ) from exc

    streams = payload.get("streams", [])
    return any(stream.get("codec_type") == "audio" for stream in streams)


def extract_mono_16k_audio(
    video_path: str | Path,
    wav_path: str | Path,
) -> np.ndarray | None:
    if not probe_has_audio_stream(video_path):
        return None

    target_wav = Path(wav_path)
    target_wav.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(AUDIO_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        "-f",
        "wav",
        str(target_wav),
    ]
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if (
        result.returncode != 0
        or not target_wav.is_file()
        or target_wav.stat().st_size < 44
    ):
        raise VideoProcessingError(AIModerationMessage.AUDIO_EXTRACTION_FAILED.value)

    with wave.open(str(target_wav), "rb") as wav_file:
        frame_count = wav_file.getnframes()
        if frame_count <= 0:
            return None
        raw = wav_file.readframes(frame_count)

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return samples if samples.size > 0 else None
