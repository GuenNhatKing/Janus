import asyncio
import json
import logging
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.core.constants import MAX_VIDEO_DURATION_MS
from app.core.exceptions import VideoDurationExceededError, VideoProcessingError
from app.core.messages import VideoMessage
from app.services.storage_services import StorageService

logger = logging.getLogger(__name__)

SEGMENT_SECONDS = 6


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    width: int
    height: int
    video_duration_ms: int
    has_audio: bool


@dataclass(frozen=True, slots=True)
class HLSProfile:
    name: str
    width: int
    height: int


class VideoProcessingService:
    def __init__(self, storage: StorageService) -> None:
        self.storage = storage

    async def process(self, video_id: UUID) -> VideoMetadata:
        work_dir = Path("/tmp") / str(video_id)
        try:
            await asyncio.to_thread(shutil.rmtree, work_dir, True)
            hls_dir = work_dir / "hls"
            hls_dir.mkdir(parents=True)
            source = work_dir / "source.mp4"
            await self.storage.download_file(f"raw/{video_id}/source.mp4", source)
            metadata = await self._probe(source)
            if metadata.video_duration_ms > MAX_VIDEO_DURATION_MS:
                raise VideoDurationExceededError(metadata.video_duration_ms)
            await self._thumbnail(
                source, hls_dir / "thumb.jpg", metadata.video_duration_ms
            )
            profiles = self._profiles(metadata.width, metadata.height)
            for profile in profiles:
                await self._encode(source, hls_dir, profile, metadata.has_audio)
            self._master_playlist(hls_dir, profiles)
            await self._upload(video_id, hls_dir)
            return metadata
        finally:
            await asyncio.to_thread(shutil.rmtree, work_dir, True)

    async def _command(self, *args: str) -> bytes:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode:
            raise VideoProcessingError(
                f"{VideoMessage.PROCESSING_COMMAND_FAILED.value}: "
                f"{args[0]}: {stderr.decode(errors='replace')[-3000:]}"
            )
        return stdout

    async def _probe(self, source: Path) -> VideoMetadata:
        output = await self._command(
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(source),
        )
        data = json.loads(output)
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"), None)
        if video is None:
            raise VideoProcessingError(VideoMessage.VIDEO_STREAM_NOT_FOUND.value)
        width, height = int(video["width"]), int(video["height"])
        rotation = 0
        for side_data in video.get("side_data_list", []):
            if "rotation" in side_data:
                rotation = int(round(float(side_data["rotation"])))
                break
        else:
            rotation = int(round(float(video.get("tags", {}).get("rotate", 0))))
        if rotation % 360 in {90, 270}:
            width, height = height, width
        duration = data.get("format", {}).get("duration") or video.get("duration")
        if duration is None:
            raise VideoProcessingError(VideoMessage.VIDEO_DURATION_UNAVAILABLE.value)
        duration_ms = round(float(duration) * 1000)
        if duration_ms <= 0:
            raise VideoProcessingError(VideoMessage.INVALID_VIDEO_DURATION.value)
        return VideoMetadata(
            width=width,
            height=height,
            video_duration_ms=duration_ms,
            has_audio=any(s.get("codec_type") == "audio" for s in streams),
        )

    async def _thumbnail(self, source: Path, target: Path, duration_ms: int) -> None:
        seeks = ("1", "0") if duration_ms >= 1000 else ("0",)
        for seek in seeks:
            target.unlink(missing_ok=True)
            try:
                await self._command(
                    "ffmpeg",
                    "-y",
                    "-ss",
                    seek,
                    "-i",
                    str(source),
                    "-map",
                    "0:v:0",
                    "-frames:v",
                    "1",
                    "-q:v",
                    "2",
                    str(target),
                )
                if target.exists() and target.stat().st_size:
                    return
            except (OSError, VideoProcessingError):
                continue
        raise VideoProcessingError(VideoMessage.THUMBNAIL_EXTRACTION_FAILED.value)

    @staticmethod
    def _profiles(width: int, height: int) -> list[HLSProfile]:
        width = max(2, width - width % 2)
        height = max(2, height - height % 2)
        short_edge = min(width, height)
        is_portrait = height > width
        targets = [(1080, 1920, 1080), (720, 1280, 720), (480, 854, 480)]
        profiles: list[HLSProfile] = []
        seen_sizes: set[tuple[int, int]] = set()
        seen_names: set[str] = set()

        for target_short_edge, landscape_width, landscape_height in targets:
            if short_edge < target_short_edge:
                continue

            max_width, max_height = (
                (landscape_height, landscape_width)
                if is_portrait
                else (landscape_width, landscape_height)
            )
            scale = min(max_width / width, max_height / height, 1.0)
            out_width = max(2, math.floor(width * scale / 2) * 2)
            out_height = max(2, math.floor(height * scale / 2) * 2)
            size = (out_width, out_height)
            if size in seen_sizes:
                continue

            profile_name = f"{min(out_width, out_height)}p"
            if profile_name in seen_names:
                continue

            profiles.append(HLSProfile(profile_name, out_width, out_height))
            seen_sizes.add(size)
            seen_names.add(profile_name)

        native_size = (width, height)
        native_name = f"{min(width, height)}p"
        if native_size not in seen_sizes and native_name not in seen_names:
            profiles.append(HLSProfile(native_name, width, height))

        return profiles

    async def _encode(
        self,
        source: Path,
        hls_dir: Path,
        profile: HLSProfile,
        has_audio: bool,
    ) -> None:
        directory = hls_dir / profile.name
        directory.mkdir(parents=True)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-vf",
            f"scale={profile.width}:{profile.height}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-force_key_frames",
            f"expr:gte(t,n_forced*{SEGMENT_SECONDS})",
        ]
        if has_audio:
            command.extend(
                ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "128k", "-ar", "48000"]
            )
        else:
            command.append("-an")
        command.extend(
            [
                "-f",
                "hls",
                "-hls_time",
                str(SEGMENT_SECONDS),
                "-hls_list_size",
                "0",
                "-hls_playlist_type",
                "vod",
                "-hls_flags",
                "independent_segments",
                "-hls_segment_filename",
                str(directory / "segment_%05d.ts"),
                str(directory / "index.m3u8"),
            ]
        )
        await self._command(*command)

    @staticmethod
    def _master_playlist(hls_dir: Path, profiles: list[HLSProfile]) -> None:
        lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
        for profile in profiles:
            playlist = hls_dir / profile.name / "index.m3u8"
            entries = playlist.read_text(encoding="utf-8").splitlines()
            segments = [line for line in entries if line and not line.startswith("#")]
            durations = [
                float(line.split(":", 1)[1].split(",", 1)[0])
                for line in entries
                if line.startswith("#EXTINF:")
            ]
            if not segments or len(segments) != len(durations):
                raise VideoProcessingError(
                    VideoMessage.HLS_PLAYLIST_INVALID.value.format(playlist=playlist)
                )
            bandwidth = max(
                math.ceil((playlist.parent / segment).stat().st_size * 8 / duration)
                for segment, duration in zip(segments, durations, strict=True)
                if duration > 0
            )
            lines.extend(
                [
                    f"#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={profile.width}x{profile.height}",
                    f"{profile.name}/index.m3u8",
                ]
            )
        (hls_dir / "master.m3u8").write_text("\n".join(lines) + "\n", encoding="utf-8")

    async def _delete_hls(self, video_id: UUID) -> None:
        objects = await self.storage.list_files(prefix=f"hls/{video_id}/")
        if objects:
            failed = await self.storage.delete_files_batch(
                [item["key"] for item in objects]
            )
            if failed:
                raise VideoProcessingError(
                    VideoMessage.HLS_OBJECTS_DELETE_FAILED.value.format(failed=failed)
                )

    async def _upload(self, video_id: UUID, hls_dir: Path) -> None:
        await self._delete_hls(video_id)
        files = sorted(
            (p for p in hls_dir.rglob("*") if p.is_file()),
            key=lambda p: (p.name == "master.m3u8", p.suffix == ".m3u8", p.as_posix()),
        )
        try:
            for path in files:
                relative = path.relative_to(hls_dir).as_posix()
                key = f"hls/{video_id}/{relative}"
                content_type = {
                    ".jpg": "image/jpeg",
                    ".m3u8": "application/vnd.apple.mpegurl",
                    ".ts": "video/mp2t",
                }.get(path.suffix, "application/octet-stream")
                with path.open("rb") as stream:
                    await self.storage.upload_file_stream(key, stream, content_type)
        except Exception:
            try:
                await self._delete_hls(video_id)
            except Exception:
                logger.exception("Không dọn được HLS objects dở dang: %s", video_id)
            raise
