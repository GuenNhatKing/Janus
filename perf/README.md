# Janus performance tests

Locust provides concurrent-user load generation, latency percentiles, CSV/HTML
reports, and custom measurements for object-storage upload throughput and the
asynchronous transcoding/AI pipeline.

## Safety first

The default host is `https://janus.guennhatking.me`, but remote runs are blocked
unless `JANUS_REMOTE_ACK=I_HAVE_AUTHORIZATION` is set. Only run against a system
you own or have explicit permission to test, during an agreed test window.
Remote runs are capped at 5 virtual users; pipeline tests are always limited to
one user and one uploaded file (maximum 100 MiB). Remote runs also require
`--run-time` and are capped at 30 minutes. Start with `-u 1 -r 1`, watch server
and worker health, and stop immediately if the service degrades.

Pipeline mode creates a real video record, uploads the supplied MP4, and queues
transcoding and AI moderation. Use a dedicated test account and a short,
non-sensitive video. The created video is not automatically deleted.

## Install

```bash
cd perf
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

## Scenarios

Set `JANUS_BASE_URL=http://127.0.0.1:8000` for a local/staging deployment, or
use the default remote host after confirming authorization.

### API latency and concurrency

Exercises `GET /health` and the public video listing:

```bash
JANUS_BASE_URL=http://127.0.0.1:8000 \
  locust -f locustfile.py --headless -u 5 -r 1 -t 2m \
  --html results-api.html --csv results-api
```

### HLS playback

Uses a published video ID, retrieves the tokenized master and variant playlists,
then downloads one segment per playback cycle:

```bash
JANUS_SCENARIO=hls JANUS_VIDEO_ID=<published-video-id> \
JANUS_BASE_URL=http://127.0.0.1:8000 \
  locust -f locustfile.py --headless -u 2 -r 1 -t 2m \
  --html results-hls.html --csv results-hls
```

### Upload, transcoding, and AI processing

Uses an access token and a local MP4, then records upload duration/throughput,
transcoding time (upload completion until `AI_MODERATING` is observed), AI
processing time (until a terminal status), and total processing time:

```bash
JANUS_SCENARIO=pipeline \
JANUS_ACCESS_TOKEN=<test-account-access-token> \
JANUS_UPLOAD_FILE=/path/to/short-test.mp4 \
JANUS_BASE_URL=http://127.0.0.1:8000 \
  locust -f locustfile.py --headless -u 1 -r 1 -t 20m \
  --html results-pipeline.html --csv results-pipeline
```

For an authorized remote pipeline test, also set
`JANUS_REMOTE_ACK=I_HAVE_AUTHORIZATION` and choose a `--run-time` no longer
than 30 minutes. Provide credentials through environment variables only; do
not commit tokens or sample media. You can keep a short-lived test token in
`perf/.env` (ignored by Git) and load it with `set -a; . ./.env; set +a`; never
paste the token into chat.

Locust reports request latency percentiles and failures; custom `PIPELINE`
entries report transcoding/AI durations. To calculate upload throughput, divide
`Object storage video upload` response bytes by its average response time in
seconds. Stage durations are polling-based, so their precision is bounded by
`JANUS_POLL_INTERVAL` (default 2 seconds); if a stage transition occurs between
polls, its individual duration may not be reported. Use server-side
metrics/logs to separate API, database, storage, transcoder, and AI-worker
bottlenecks.

## Latest authorized baseline

Run on 2026-12-27 against the configured server with 1 and 5 virtual users for
30 seconds per API/HLS profile:

- API at 5 users: `GET /videos` p95 860 ms; 108 requests total, no HTTP failures.
- HLS at 5 users: playlist p95 710-720 ms; segment p95 7.5 s; 136 requests total,
  no HTTP failures.
- Five upload/pipeline samples were run sequentially, one user at a time. Their
  upload-to-terminal times ranged from 38.6 to 296.1 seconds. All reached a
  terminal moderation status; the status was `REJECTED` for these sample videos.
- `food_2.mp4` (150.6 MiB) was skipped because it exceeds the 100 MiB test limit.

These are short, low-load measurements, not a saturation or soak test and not
an SLO assessment. Locust HTML/CSV reports are generated under `perf/` and
ignored by Git; regenerate them when comparing a later deployment.
