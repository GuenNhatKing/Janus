from __future__ import annotations

import ctypes
import gc
import logging
import os
import site
from pathlib import Path
from typing import Any

import torch

from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage

logger = logging.getLogger(__name__)

_cuda_libs_preloaded = False
_CUDA_LIB_PATTERNS = (
    "libcudart.so.*",
    "libnvJitLink.so.*",
    "libcublasLt.so.*",
    "libcublas.so.*",
    "libcufft.so.*",
    "libcurand.so.*",
    "libcudnn*.so.*",
)


class InsufficientGPUMemoryError(Exception):
    def __init__(self, free_mb: int, required_mb: int) -> None:
        self.free_mb = free_mb
        self.required_mb = required_mb
        super().__init__(
            AIModerationMessage.GPU_INSUFFICIENT_VRAM.value.format(
                free_mb=free_mb,
                required_mb=required_mb,
            )
        )


def gpu_backpressure_key(queue_name: str) -> str:
    return f"{queue_name}:gpu-backpressure"


def preload_nvidia_cuda_libs() -> None:
    """Preload pip-installed CUDA/cuDNN libs into global symbol space."""
    global _cuda_libs_preloaded
    if _cuda_libs_preloaded:
        return

    candidate_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for root in site.getsitepackages():
        nvidia_dir = Path(root) / "nvidia"
        if not nvidia_dir.is_dir():
            continue
        for lib_dir in sorted(nvidia_dir.glob("*/lib")):
            if lib_dir.is_dir() and lib_dir not in seen_dirs:
                seen_dirs.add(lib_dir)
                candidate_dirs.append(lib_dir)

    if candidate_dirs:
        existing_ld = os.environ.get("LD_LIBRARY_PATH", "")
        new_paths = [str(lib_dir) for lib_dir in candidate_dirs]
        os.environ["LD_LIBRARY_PATH"] = (
            ":".join(new_paths)
            if not existing_ld
            else f"{':'.join(new_paths)}:{existing_ld}"
        )

    for pattern in _CUDA_LIB_PATTERNS:
        for lib_dir in candidate_dirs:
            for lib_path in sorted(lib_dir.glob(pattern)):
                try:
                    ctypes.CDLL(str(lib_path), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    logger.debug(
                        "Could not preload CUDA library %s",
                        lib_path,
                        exc_info=True,
                    )

    _cuda_libs_preloaded = True


def ensure_cuda_device(preferred_device: str | None = None) -> torch.device:
    if preferred_device is not None:
        device = torch.device(preferred_device)
        if device.type == "cuda" and not torch.cuda.is_available():
            raise VideoProcessingError(AIModerationMessage.GPU_NOT_AVAILABLE.value)
        return device

    if not torch.cuda.is_available():
        raise VideoProcessingError(AIModerationMessage.GPU_NOT_AVAILABLE.value)
    return torch.device("cuda")


def check_gpu_vram_available(
    device: torch.device,
    min_free_mb: int,
) -> tuple[bool, int, int]:
    if device.type != "cuda" or min_free_mb <= 0:
        return True, 0, 0

    free_bytes, total_bytes = torch.cuda.mem_get_info(device)
    required_bytes = min_free_mb * 1024 * 1024
    if free_bytes < required_bytes:
        gc.collect()
        torch.cuda.empty_cache()
        free_bytes, total_bytes = torch.cuda.mem_get_info(device)

    free_mb = free_bytes // (1024 * 1024)
    total_mb = total_bytes // (1024 * 1024)
    return free_bytes >= required_bytes, free_mb, total_mb


async def ensure_gpu_vram_or_defer(
    ctx: dict[str, Any],
    *,
    device: torch.device,
    queue_name: str,
    min_free_mb: int,
    defer_seconds: int,
) -> None:
    has_vram, free_mb, total_mb = check_gpu_vram_available(device, min_free_mb)
    if has_vram:
        return

    redis = ctx.get("redis")
    if redis is not None:
        await redis.set(
            gpu_backpressure_key(queue_name),
            "1",
            ex=max(5, defer_seconds),
        )

    logger.warning(
        "Deferring job on queue=%s due to insufficient GPU VRAM: "
        "free=%sMiB required=%sMiB total=%sMiB defer=%ss",
        queue_name,
        free_mb,
        min_free_mb,
        total_mb,
        defer_seconds,
    )
    raise InsufficientGPUMemoryError(free_mb=free_mb, required_mb=min_free_mb)
