import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

from locust import HttpUser, between, events, task
from locust.exception import StopTest

API_PREFIX = "/api/v1"
DEFAULT_HOST = "https://janus.guennhatking.me"
REMOTE_ACK = "I_HAVE_AUTHORIZATION"
MAX_REMOTE_USERS = 5
MAX_REMOTE_DURATION_SECONDS = 30 * 60
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
TERMINAL_VIDEO_STATUSES = {"PUBLISHED", "PENDING_REVIEW", "REJECTED", "FAILED"}
SCENARIO = os.getenv("JANUS_SCENARIO", "api").strip().lower()
VIDEO_ID = os.getenv("JANUS_VIDEO_ID", "").strip()
ACCESS_TOKEN = os.getenv("JANUS_ACCESS_TOKEN", "").strip()
UPLOAD_FILE = os.getenv("JANUS_UPLOAD_FILE", "").strip()
POLL_INTERVAL = max(1.0, float(os.getenv("JANUS_POLL_INTERVAL", "2")))
PIPELINE_TIMEOUT = max(30.0, float(os.getenv("JANUS_PIPELINE_TIMEOUT", "900")))


def _is_local_host(host: str) -> bool:
    parsed = urlparse(host)
    return parsed.hostname in {"localhost", "127.0.0.1", "::1"}


def _duration_seconds(value: str | int | None) -> int | None:
    if isinstance(value, int):
        return value
    if not value:
        return None
    match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", value)
    if match is None:
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


@events.test_start.add_listener
def enforce_safe_test_limits(environment, **_kwargs):
    host = environment.host or os.getenv("JANUS_BASE_URL", DEFAULT_HOST)
    parsed = urlparse(host)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise StopTest("JANUS_BASE_URL must be an absolute http(s) URL.")

    users = environment.parsed_options.num_users
    if not _is_local_host(host):
        if os.getenv("JANUS_REMOTE_ACK") != REMOTE_ACK:
            raise StopTest(
                f"Remote load testing is disabled. Set JANUS_REMOTE_ACK={REMOTE_ACK} "
                "only after confirming authorization and a maintenance window."
            )
        if users > MAX_REMOTE_USERS:
            raise StopTest(
                f"Remote tests are limited to {MAX_REMOTE_USERS} concurrent users."
            )
        duration = _duration_seconds(environment.parsed_options.run_time)
        if (
            duration is None
            or duration <= 0
            or duration > MAX_REMOTE_DURATION_SECONDS
        ):
            raise StopTest(
                "Remote tests require --run-time and are limited to 30 minutes."
            )

    if SCENARIO not in {"api", "hls", "pipeline"}:
        raise StopTest("JANUS_SCENARIO must be api, hls, or pipeline.")
    if SCENARIO == "hls" and not VIDEO_ID:
        raise StopTest("Set JANUS_VIDEO_ID to a published video for HLS tests.")
    if SCENARIO == "pipeline":
        if users != 1:
            raise StopTest("Pipeline tests must run with exactly one user.")
        if not ACCESS_TOKEN or not UPLOAD_FILE:
            raise StopTest(
                "Pipeline tests require JANUS_ACCESS_TOKEN and JANUS_UPLOAD_FILE."
            )
        if not Path(UPLOAD_FILE).is_file():
            raise StopTest(f"Upload file does not exist: {UPLOAD_FILE}")
        upload_size = Path(UPLOAD_FILE).stat().st_size
        if upload_size == 0:
            raise StopTest("Pipeline test videos must not be empty.")
        if upload_size > MAX_UPLOAD_BYTES:
            raise StopTest("Pipeline test videos must be 100 MiB or smaller.")


class JanusUser(HttpUser):
    host = os.getenv("JANUS_BASE_URL", DEFAULT_HOST).rstrip("/")
    wait_time = between(1, 3)

    def on_start(self):
        if ACCESS_TOKEN:
            self.client.headers["Authorization"] = f"Bearer {ACCESS_TOKEN}"
        self.pipeline_started = False

    @task
    def run_selected_scenario(self):
        if SCENARIO == "api":
            self.run_api_scenario()
        elif SCENARIO == "hls":
            self.run_hls_scenario()
        elif not self.pipeline_started:
            self.pipeline_started = True
            try:
                self.run_pipeline_scenario()
            finally:
                self.environment.runner.quit()

    def run_api_scenario(self):
        self.client.get("/health", name="GET /health")
        self.client.get(
            f"{API_PREFIX}/videos/?page=1&page_size=20",
            name="GET /videos",
        )

    def run_hls_scenario(self):
        import requests

        playback = self.client.get(
            f"{API_PREFIX}/videos/{VIDEO_ID}/playback",
            name="GET /videos/{video_id}/playback",
        )
        if playback.status_code != 200:
            return

        playback_url = urljoin(self.host, playback.json()["playback_url"])
        master = self.client.get(
            playback_url,
            name="GET HLS master playlist",
        )
        if master.status_code != 200:
            return

        playlist_uri = next(
            (
                line.strip()
                for line in master.text.splitlines()
                if line.strip() and not line.startswith("#")
            ),
            None,
        )
        if playlist_uri is None:
            master.failure("HLS master playlist contains no variant URI")
            return

        variant_url = urljoin(playback_url, playlist_uri)
        variant = self.client.get(variant_url, name="GET HLS variant playlist")
        if variant.status_code != 200:
            return

        segment_url = next(
            (
                line.strip()
                for line in variant.text.splitlines()
                if line.strip() and not line.startswith("#")
            ),
            None,
        )
        if segment_url is None or not segment_url.startswith(("http://", "https://")):
            variant.failure("HLS variant playlist contains no absolute segment URL")
            return
        started = time.perf_counter()
        segment_error = None
        segment_length = 0
        try:
            response = requests.get(segment_url, timeout=(10, 60))
            segment_length = len(response.content)
            if not response.ok:
                segment_error = RuntimeError(
                    f"Segment download returned HTTP {response.status_code}"
                )
        except requests.RequestException as error:
            segment_error = error
        events.request.fire(
            request_type="GET",
            name="GET HLS segment",
            response_time=(time.perf_counter() - started) * 1000,
            response_length=segment_length,
            exception=segment_error,
            context={},
        )

    def run_pipeline_scenario(self):
        import requests

        video_path = Path(UPLOAD_FILE)
        video_size = video_path.stat().st_size
        created = self.client.post(
            f"{API_PREFIX}/videos/",
            json={"mime_type": "video/mp4", "caption": "Locust performance test"},
            name="POST /videos (create upload)",
        )
        if created.status_code != 201:
            return

        upload = created.json()
        upload_url = upload["upload_url"]
        upload_origin = urlparse(upload_url)
        if upload_origin.scheme not in {"http", "https"} or not upload_origin.hostname:
            created.failure("API returned an invalid upload URL")
            return

        upload_started = time.perf_counter()
        upload_error = None
        upload_status = None
        try:
            with video_path.open("rb") as source:
                response = requests.put(
                    upload_url,
                    data=source,
                    headers={"Content-Type": "video/mp4"},
                    timeout=(10, 900),
                )
            upload_status = response.status_code
            if not response.ok:
                upload_error = RuntimeError(
                    f"Upload returned HTTP {response.status_code}"
                )
        except requests.RequestException as error:
            upload_error = error
        upload_elapsed_ms = (time.perf_counter() - upload_started) * 1000
        events.request.fire(
            request_type="PUT",
            name="Object storage video upload",
            response_time=upload_elapsed_ms,
            response_length=video_size if upload_error is None else 0,
            exception=upload_error,
            context={"status_code": upload_status},
        )
        if upload_error is not None:
            return

        video_id = upload["video_id"]
        completed = self.client.post(
            f"{API_PREFIX}/videos/{video_id}/complete-upload",
            name="POST /videos/{video_id}/complete-upload",
        )
        if completed.status_code != 200:
            return

        pipeline_started = time.perf_counter()
        transcode_ms = None
        ai_ms = None
        deadline = pipeline_started + PIPELINE_TIMEOUT
        failure = None

        while time.perf_counter() < deadline:
            detail = self.client.get(
                f"{API_PREFIX}/videos/{video_id}",
                name="GET /videos/{video_id} (pipeline polling)",
            )
            if detail.status_code != 200:
                failure = RuntimeError(
                    f"Video polling returned HTTP {detail.status_code}"
                )
                break

            video_status = detail.json().get("status")
            elapsed_ms = (time.perf_counter() - pipeline_started) * 1000
            if video_status == "AI_MODERATING" and transcode_ms is None:
                transcode_ms = elapsed_ms
            if video_status in TERMINAL_VIDEO_STATUSES:
                if video_status == "FAILED":
                    failure = RuntimeError("Video processing reached FAILED")
                if transcode_ms is not None:
                    ai_ms = elapsed_ms - transcode_ms
                break
            time.sleep(POLL_INTERVAL)
        else:
            failure = TimeoutError(
                f"Video did not reach a terminal status within {PIPELINE_TIMEOUT:.0f}s"
            )

        if transcode_ms is not None:
            _fire_pipeline_metric("Transcoding until AI moderation", transcode_ms)
        if ai_ms is not None:
            _fire_pipeline_metric("AI moderation until terminal status", ai_ms)
        _fire_pipeline_metric(
            "Upload complete to terminal status",
            (time.perf_counter() - pipeline_started) * 1000,
            exception=failure,
        )


def _fire_pipeline_metric(name: str, elapsed_ms: float, exception=None):
    events.request.fire(
        request_type="PIPELINE",
        name=name,
        response_time=elapsed_ms,
        response_length=0,
        exception=exception,
        context={},
    )
