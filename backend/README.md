# Janus Backend

Backend của nền tảng chia sẻ video **Janus**, cung cấp RESTful API cho ứng dụng Frontend, hệ thống phân quyền 4 cấp (`USER`, `MODERATOR`, `ADMIN`, `SUPER_ADMIN`), pipeline xử lý video sang chuẩn phát trực tuyến **HLS**, và pipeline kiểm duyệt nội dung tự động bằng AI (**NSFW** & **Violence**) chạy bất đồng bộ qua **Transactional Outbox + Redis/ARQ**.

---

## Mục lục

1. [Công nghệ sử dụng](#1-công-nghệ-sử-dụng)
2. [Kiến trúc & Cấu trúc thư mục](#2-kiến-trúc--cấu-trúc-thư-mục)
3. [Cấu hình môi trường & Model Checkpoints](#3-cấu-hình-môi-trường--model-checkpoints)
4. [Cài đặt & Khởi chạy Local](#4-cài-đặt--khởi-chạy-local)
5. [Phân quyền (RBAC) & Quy ước API Contract](#5-phân-quyền-rbac--quy-ước-api-contract)
6. [Danh mục API Endpoints (81 routes)](#6-danh-mục-api-endpoints-81-routes)
7. [Luồng Upload, Transcoding HLS & Playback](#7-luồng-upload-transcoding-hls--playback)
8. [Pipeline Kiểm duyệt Video bằng AI](#8-pipeline-kiểm-duyệt-video-bằng-ai)
9. [Feed cá nhân hóa & Tracking hành vi](#9-feed-cá-nhân-hóa--tracking-hành-vi)
10. [Kiểm thử & Quy chuẩn Mã nguồn](#10-kiểm-thử--quy-chuẩn-mã-nguồn)

---

## 1. Công nghệ sử dụng

- **Ngôn ngữ & Quản lý gói:** Python 3.11+, `uv`
- **Web Framework:** FastAPI, Pydantic v2, Uvicorn
- **Cơ sở dữ liệu & ORM:** PostgreSQL, SQLAlchemy 2.x (Async), `asyncpg`, Alembic
- **Hàng đợi & Xử lý nền:** Redis 7+, ARQ (6 tiến trình worker chuyên biệt)
- **Lưu trữ & Xử lý Video:** S3-compatible Object Storage (`aioboto3`), FFmpeg / FFprobe, OpenCV
- **AI Moderation:** PyTorch, Torchvision (`ResNet50FCN` cho NSFW và `SlowFast R50` thuần `torch.nn` cho Violence)
- **Bảo mật:** JWT (`PyJWT` cho Access, Refresh token rotation + reuse detection, và Playback token), `pwdlib[argon2]`, SMTP Email OTP
- **Kiểm thử & Linting:** Pytest, `pytest-asyncio`, HTTPX, `aiosqlite`, Ruff

---

## 2. Kiến trúc & Cấu trúc thư mục

### Kiến trúc phân tầng

Ứng dụng tuân thủ chặt chẽ kiến trúc 4 tầng (chi tiết trong [CODING_STYLE.md](./CODING_STYLE.md)):

```text
API (FastAPI Router) -> Service (Business Logic & Transaction) -> Repository (Data Access) -> Model (SQLAlchemy ORM)
```

- **API (`src/app/api/`):** Định tuyến HTTP, validate request/response schema, dependency injection và mã trạng thái HTTP.
- **Service (`src/app/services/`):** Chứa toàn bộ quy tắc nghiệp vụ, kiểm tra quyền, điều phối lưu trữ/outbox và làm chủ ranh giới transaction (`commit` / `rollback`).
- **Repository (`src/app/repositories/`):** Kế thừa `BaseRepository[Model]`, thực thi truy vấn SQLAlchemy 2.x (`select`, `update`, `flush`), không tự `commit`.
- **Model (`src/app/models/`):** Định nghĩa bảng, khóa ngoại, index, check constraint và quan hệ ORM.

### Kiến trúc Worker & Transactional Outbox

Mọi tác vụ nền đều được ghi vào bảng `outbox_events` trong **cùng transaction DB** với thao tác nghiệp vụ, và được tách rõ thành 2 nhóm hoàn toàn độc lập về Redis:

- **Nhóm Web (`compose_web.yaml`, dùng chung Redis của Web):** `web-worker` và `email-worker` — luôn chạy 24/7 cho Email OTP/cảnh báo, đồng bộ Feed index, flush tracking và decay trending.
- **Nhóm Workers nặng (`compose_workers.yaml`, mỗi máy dùng `worker-redis` riêng):** `dispatcher`, `video-worker`, `nsfw-worker`, `violence-worker`, `embedding-worker` — có thể mở thêm nhiều máy chạy song song chỉ với kết nối PostgreSQL & S3.

| Tiến trình | Nhóm / Redis | Entrypoint | Redis Queue | Trách nhiệm |
| --- | --- | --- | --- | --- |
| `web-worker` | Web (`redis`) | `arq web_worker.WebWorkerSettings` | `janus:web:queue` | Warm-up feed index nếu Redis trống, điều phối email outbox (`EMAIL_*`), xử lý `sync_video_feed_index`, chạy cron `flush_video_tracking_events` và `decay_video_trending_labels`. |
| `email-worker` | Web (`redis`) | `arq email_worker.EmailWorkerSettings` | `arq:queue` | Gửi email mã OTP xác thực tài khoản và thông báo cảnh cáo/đình chỉ từ Moderator. |
| `dispatcher` | Workers (`worker-redis`) | `arq worker.WorkerSettings` | `janus:outbox:queue` | Quét bảng `outbox_events` (`PENDING`) cho các queue nặng có `:health-check` sống trên `worker-redis` cục bộ, giới hạn số lượng theo slot trống (`WORKER_HEAVY_QUEUE_MAX_DEPTH`). |
| `video-worker` | Workers (`worker-redis`) | `arq video_worker.VideoWorkerSettings` | `janus:video:queue` | Tải video gốc, đọc metadata qua FFprobe, trích xuất thumbnail, encode HLS và khởi tạo 2 job AI moderation. |
| `nsfw-worker` | Workers (`worker-redis`) | `arq nsfw_worker.NSFWWorkerSettings` | `janus:nsfw:queue` | Nạp model `ResNet50FCN` khi khởi động và phân tích nội dung nhạy cảm (NSFW). |
| `violence-worker` | Workers (`worker-redis`) | `arq violence_worker.ViolenceWorkerSettings` | `janus:violence:queue` | Nạp model `SlowFast R50` khi khởi động và phân tích hành vi bạo lực (Violence). |
| `embedding-worker` | Workers (`worker-redis`) | `arq embedding_worker.VideoEmbeddingWorkerSettings` | `janus:embedding:queue` | Xử lý outbox event `sync_video_embedding` để đồng bộ hoặc xóa vector embedding `BAAI/bge-m3` trong bảng `video_embeddings` (`pgvector`) khi video publish, sửa metadata/nhãn hoặc bị xóa. |

### Cấu trúc thư mục

```text
backend/
├── alembic/                  # Cấu hình và các phiên bản migration Alembic
├── scripts/
│   └── super_admin.py        # Script CLI khởi tạo tài khoản SUPER_ADMIN đầu tiên
├── src/
│   ├── app/
│   │   ├── ai/
│   │   │   ├── nsfw/         # Model ResNet50FCN, lọc frame (dHash/SSIM), gom evidence NSFW
│   │   │   └── violence/     # Model SlowFast R50 (torch.nn), cắt clip Slow/Fast, gom evidence Violence
│   │   ├── api/v1/           # Các router: auth, user, video, comment, label, moderation, admin
│   │   ├── core/             # Config, security/JWT, enums, exceptions, messages, validators, dependencies
│   │   ├── models/           # SQLAlchemy 2.x ORM models & mixins
│   │   ├── repositories/     # Lớp truy xuất CSDL
│   │   ├── schemas/          # Pydantic v2 request/response DTOs
│   │   ├── services/         # Lớp xử lý nghiệp vụ
│   │   └── main.py           # Khởi tạo FastAPI app, lifespan Redis, CORS, /health
│   ├── model-weights/        # Thư mục đặt file trọng số AI (.pth) - được Git ignore
│   ├── web_worker.py         # Web outbox, feed sync, tracking flush & trending decay ARQ worker
│   ├── worker.py             # Heavy-task outbox dispatcher worker (multi-machine safe)
│   ├── email_worker.py       # Email ARQ worker
│   ├── video_worker.py       # Video transcoding ARQ worker
│   ├── nsfw_worker.py        # NSFW AI moderation ARQ worker
│   ├── violence_worker.py    # Violence AI moderation ARQ worker
│   └── embedding_worker.py   # BGE-M3 embedding sync ARQ worker
├── tests/
│   ├── api/v1/               # Bộ test tích hợp toàn bộ 81 HTTP endpoints, API contracts & tracking/feed
│   ├── services/             # Bộ test AIModerationService và tracking/feed pipeline
│   └── conftest.py           # Fixtures dùng chung (in-memory SQLite, FakeStorageService, FakeRedisClient, AsyncClient)
├── CODING_STYLE.md           # Quy chuẩn lập trình của Backend
├── Dockerfile                # Multi-stage Docker build (uv + python:3.11-slim + ffmpeg)
└── pyproject.toml            # Khai báo dependencies, cấu hình pytest & ruff
```

---

## 3. Cấu hình môi trường & Model Checkpoints

### Biến môi trường (`backend/.env`)

Sao chép từ `.env.example` sang `.env` và cập nhật thông số:

```bash
cp .env.example .env
```

| Nhóm | Biến môi trường | Mặc định | Mô tả |
| --- | --- | --- | --- |
| **Database** | `DATABASE_URL` | *(bắt buộc)* | Chuỗi kết nối PostgreSQL async, ví dụ `postgresql+asyncpg://user:pass@localhost:5432/janus_db`. |
| **Redis** | `REDIS_URL` | `redis://localhost:6379` | Địa chỉ kết nối Redis cho cache/ARQ queue. |
| **Redis** | `REDIS_POOL_MAX_CONNECTIONS` | `20` | Số kết nối tối đa trong Redis connection pool. |
| **Semantic Search** | `EMBEDDING_MODEL_NAME` | `BAAI/bge-m3` | Tên model HuggingFace local cho `embedding-worker` đồng bộ vector video. |
| **Semantic Search** | `EMBEDDING_CACHE_DIR` | `/app/model-cache` | Thư mục cache weights của model embedding trên `embedding-worker`. |
| **Semantic Search** | `EMBEDDING_API_BASE_URL` | `""` | Base URL chuẩn OpenAI-compatible để `backend` tạo vector truy vấn tìm kiếm (ví dụ Cloudflare Workers AI `/ai/v1`). |
| **Semantic Search** | `EMBEDDING_API_KEY` | `""` | API key/token cho dịch vụ embedding ngoài khi tìm kiếm hybrid. |
| **Semantic Search** | `EMBEDDING_API_MODEL` | `@cf/baai/bge-m3` | Tên model truyền lên API embedding ngoài (phải trả về vector `1024` chiều khớp `BAAI/bge-m3`). |
| **Semantic Search** | `EMBEDDING_API_TIMEOUT_SECONDS` | `5.0` | Thời gian chờ tối đa (giây) khi gọi API embedding ngoài trước khi tự động fallback về tìm kiếm từ khóa. |
| **Storage (S3)** | `S3_ACCESS_KEY_ID` | *(bắt buộc)* | Access key cho S3 / MinIO / Cloudflare R2. |
| **Storage (S3)** | `S3_SECRET_ACCESS_KEY` | *(bắt buộc)* | Secret key cho S3-compatible storage. |
| **Storage (S3)** | `S3_BUCKET_NAME` | *(bắt buộc)* | Tên bucket lưu trữ raw video, HLS và thumbnail. |
| **Storage (S3)** | `S3_REGION` | *(bắt buộc)* | Region của bucket (ví dụ `ap-southeast-1`). |
| **Storage (S3)** | `S3_ENDPOINT_URL` | *(bắt buộc)* | Endpoint S3-compatible. |
| **Auth / JWT** | `SECRET_KEY` | *(bắt buộc)* | Khóa bí mật ký Access/Refresh/Playback JWT. |
| **Auth / JWT** | `ALGORITHM` | `HS256` | Thuật toán ký JWT. |
| **Auth / JWT** | `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Thời hạn Access Token (phút). |
| **Auth / JWT** | `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Thời hạn Refresh Token (ngày). |
| **CORS** | `BACKEND_CORS_ORIGINS` | `["http://localhost:3000"]` | Danh sách origin được phép gọi API (định dạng mảng JSON). |
| **SMTP** | `SMTP_HOST` | *(bắt buộc)* | Máy chủ SMTP gửi email. |
| **SMTP** | `SMTP_PORT` | `587` | Cổng SMTP. |
| **SMTP** | `SMTP_USER` / `SMTP_PASSWORD` | *(bắt buộc)* | Tài khoản và mật khẩu ứng dụng SMTP. |

### Model Checkpoints

Đặt 2 file trọng số tại `backend/src/model-weights/` trước khi khởi chạy hai AI workers hoặc trước khi build Docker image:

| Pipeline | Đường dẫn file checkpoint |
| --- | --- |
| **NSFW** | `backend/src/model-weights/resnet50_nsfw_best.pth` |
| **Violence** | `backend/src/model-weights/slowfast_r50_violence_best.pth` |

> Thư mục `src/model-weights/` đã được cấu hình trong `.gitignore` để không đẩy file trọng số lên Git.

---

## 4. Cài đặt & Khởi chạy Local

Yêu cầu hệ thống khi chạy ngoài Docker: **Python 3.11+**, **uv**, **FFmpeg** (kèm `ffprobe`), **PostgreSQL**, **Redis**, và **S3-compatible storage**.

```bash
cd backend

# 1. Cài đặt toàn bộ dependencies (bao gồm dev dependencies)
uv sync

# 2. Chạy migration cập nhật schema lên PostgreSQL
uv run alembic upgrade head

# 3. Chạy FastAPI server (http://localhost:8000 | Swagger UI: http://localhost:8000/docs)
PYTHONPATH=src uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Chạy các tiến trình xử lý nền (mỗi worker mở trên một terminal hoặc quản lý qua Docker Compose):

```bash
PYTHONPATH=src uv run arq web_worker.WebWorkerSettings
PYTHONPATH=src uv run arq email_worker.EmailWorkerSettings
PYTHONPATH=src uv run arq worker.WorkerSettings
PYTHONPATH=src uv run arq video_worker.VideoWorkerSettings
PYTHONPATH=src uv run arq nsfw_worker.NSFWWorkerSettings
PYTHONPATH=src uv run arq violence_worker.ViolenceWorkerSettings
PYTHONPATH=src uv run arq embedding_worker.VideoEmbeddingWorkerSettings
```

Khởi tạo tài khoản **SUPER_ADMIN** đầu tiên (khi API và `email-worker` đang chạy):

```bash
PYTHONPATH=src uv run python scripts/super_admin.py
```

---

## 5. Phân quyền (RBAC) & Quy ước API Contract

### Bốn cấp vai trò (`UserRole`)

- **`USER`:** Đăng ký/xác thực email, quản lý hồ sơ, upload & quản lý video cá nhân, phát video HLS, bình luận/reply, like, bookmark, follow, báo cáo vi phạm (video/comment) và gửi khiếu nại (appeal) khi video bị từ chối.
- **`MODERATOR`:** Toàn quyền xem hàng đợi kiểm duyệt và **thực thi nghiệp vụ kiểm duyệt** (claim/release/approve/reject video `PENDING_REVIEW`, ẩn bình luận vi phạm, xử lý report `RESOLVED`/`DISMISSED`, quyết định khiếu nại `APPROVED`/`REJECTED` của moderator khác, gửi cảnh cáo hoặc tạm đình chỉ quyền đăng video/bình luận của `USER` theo mốc `3 | 7 | 14 | 30` ngày).
- **`ADMIN`:** Xem toàn bộ dữ liệu kiểm duyệt (chỉ đọc ở `/api/v1/mod/*`, không trực tiếp duyệt thay Moderator), quản lý nhãn (`/admin/labels`), quản lý `USER` & `MODERATOR`, xóa video vi phạm (`/admin/videos/{id}`), giám sát & retry job thất bại (`/admin/jobs`), xem thống kê dashboard và nhật ký hệ thống (`audit-logs`).
- **`SUPER_ADMIN`:** Kế thừa toàn bộ quyền của `ADMIN`, bổ sung quyền tạo/hạ quyền/khóa/xóa mềm các tài khoản `ADMIN` khác (không ai được xóa hoặc hạ quyền `SUPER_ADMIN`).

### Quy ước Response & Error dành cho Frontend

1. **Tài liệu OpenAPI trực tiếp:** Truy cập `/docs` (Swagger UI) hoặc `/openapi.json` để sinh TypeScript types tự động.
2. **Cấu trúc phân trang chuẩn (`page >= 1`, `1 <= page_size <= 100`):**
   ```json
   {
     "items": [],
     "total": 42,
     "page": 1,
     "page_size": 20,
     "total_pages": 3
   }
   ```
3. **Cấu trúc lỗi thống nhất:**
   - **Lỗi nghiệp vụ / xác thực / phân quyền (`400`, `401`, `403`, `404`, `409`, `429`, `502`):**
     ```json
     {
       "detail": "Thông báo lỗi tiếng Việt hiển thị được ngay cho người dùng"
     }
     ```
     *(Với mã `429` khi gửi lại OTP quá nhanh, response đính kèm header `Retry-After` tính bằng giây.)*
   - **Lỗi dữ liệu đầu vào (`422 Unprocessable Content`):**
     ```json
     {
       "detail": [
         {
           "loc": ["body", "email"],
           "msg": "value is not a valid email address...",
           "type": "value_error"
         }
       ]
     }
     ```

---

## 6. Danh mục API Endpoints (81 routes)

- **Healthcheck:** `GET /health` -> `{"status": "ok"}`
- **Base URL cho các nhóm dưới đây:** `/api/v1`
- **Ký hiệu:** `Auth` (yêu cầu Bearer token), `Owner` (chủ sở hữu tài nguyên), `Pagination` (`page`, `page_size`), `Search` (`search`), `Filter` (lọc theo query params).

### 6.1. Auth (`/api/v1/auth`) — 7 endpoints
- `POST /auth/register` — Đăng ký tài khoản mới và phát sinh OTP xác thực email qua Outbox.
- `POST /auth/email-verification/request` — Yêu cầu gửi lại mã OTP (có áp dụng cooldown `429` + `Retry-After`).
- `POST /auth/email-verification/confirm` — Xác thực email bằng mã OTP (giới hạn số lần thử sai).
- `POST /auth/login` — Đăng nhập bằng `username` hoặc `email` (`OAuth2PasswordRequestForm`), trả `access_token` & `refresh_token`.
- `POST /auth/logout` — `Auth`; thu hồi Access Token hiện tại (blacklist).
- `POST /auth/refresh` — Xoay vòng (rotation) Refresh Token; tự động khóa cả token family nếu phát hiện reuse attack.
- `POST /auth/change-password` — `Auth`; đổi mật khẩu và vô hiệu hóa toàn bộ token cũ thông qua `token_version`.

### 6.2. Users (`/api/v1/users`) — 16 endpoints
- `GET /users/` — `Search`, `Pagination`; tìm kiếm người dùng đang hoạt động.
- `GET /users/me` — `Auth`; thông tin chi tiết tài khoản hiện tại (bao gồm email, role).
- `PATCH /users/me` — `Auth`; cập nhật `username`, `display_name`, `bio`.
- `POST /users/me/avatar/upload-url` — `Auth`; nhận `mime_type`, lấy presigned PUT URL cho `avatars/{user_id}/update.{ext}` (JPEG/PNG/WebP, tối đa 5 MiB).
- `POST /users/me/avatar/complete-upload` — `Auth`; nhận lại `mime_type`, kiểm tra file staging, copy `update.{ext}` thành `current.{ext}` và trả `avatar_url` đã ký.
- `GET /users/me/liked-videos` — `Auth`, `Pagination`; danh sách video đã thích còn hiển thị hợp lệ.
- `GET /users/me/bookmarks` — `Auth`, `Pagination`; danh sách video đã lưu.
- `GET /users/me/reports` — `Auth`, `Pagination`; danh sách báo cáo video đã gửi.
- `GET /users/me/appeals` — `Auth`, `Pagination`; danh sách khiếu nại video đã gửi.
- `GET /users/{user_id}` — Thông tin hồ sơ công khai của người dùng (ẩn email).
- `GET /users/{user_id}/avatar/download-url` — URL tải avatar (presigned khi lưu trên Object Storage).
- `GET /users/{user_id}/videos` — `Search`, `Filter` (`status`, `visibility`), `Pagination` (khách chỉ thấy `PUBLIC` + `PUBLISHED`; chủ tài khoản thấy toàn bộ video chưa xóa của mình).
- `GET /users/{user_id}/followings` — `Pagination`; danh sách đang theo dõi.
- `GET /users/{user_id}/followers` — `Pagination`; danh sách người theo dõi.
- `PUT /users/{user_id}/follow` — `Auth`; theo dõi người dùng (idempotent `204`), tùy chọn body `{"source_video_id": "<uuid>"}` để ghi nhận tracking `FOLLOW` (nếu bỏ trống sẽ tự dò video gần nhất của tác giả trong `user:seen:{user_id}`).
- `DELETE /users/{user_id}/follow` — `Auth`; bỏ theo dõi người dùng (idempotent `204`).

### 6.3. Videos (`/api/v1/videos`) — 21 endpoints
- `GET /videos/feed` — `Auth`; lấy feed video cá nhân hóa (`limit` từ `1..20`, mặc định `10`), trả kèm `owner`, `labels`, `playback_url` (Playback JWT) và `playback_expires_in`.
- `GET /videos/` — `Search`, `Filter` (`status`, `visibility`, `owner_id`, `search_mode`: `keyword` \| `hybrid`), `Pagination`. Khi `search_mode=hybrid`, API tạo query embedding bằng `BAAI/bge-m3` và kết hợp keyword + cosine distance (`pgvector`); nếu encoder lỗi sẽ tự động fallback về `keyword`.
- `POST /videos/` — `Auth`; khởi tạo bản ghi video (`UPLOADING`) và nhận presigned upload URL.
- `POST /videos/{video_id}/upload-url` — `Auth`, `Owner`; cấp lại presigned upload URL khi video vẫn đang `UPLOADING`.
- `POST /videos/{video_id}/complete-upload` — `Auth`, `Owner`; kiểm tra file trên storage (khác rỗng), chuyển sang `TRANSCODING` và tạo Outbox event (idempotent).
- `GET /videos/{video_id}` — Xem chi tiết video (kèm danh sách `labels`).
- `PATCH /videos/{video_id}` — `Auth`, `Owner`; cập nhật `caption`, `description`, `visibility`, `allow_comments`, `thumbnail_path` (gán thumbnail mới yêu cầu video đã `PUBLISHED`).
- `DELETE /videos/{video_id}` — `Auth`, `Owner`; xóa file trên storage (`raw/` & `hls/`) và soft-delete video.
- `GET /videos/{video_id}/playback` — Cấp `playback_url` kèm Playback JWT ngắn hạn.
- `GET /videos/{video_id}/hls/{playlist_path}` — Xác thực query `token`, trả HLS playlist (`application/vnd.apple.mpegurl`) đã được rewrite URL sang endpoint HLS con hoặc presigned download URL.
- `POST /videos/{video_id}/view` — `Auth`; ghi nhận phiên xem video (`event_id`, `watch_time`, `replay_count`), dedup theo `event_id` và trả `{"accepted", "qualified_view"}` (`qualified_view` khi `watch_time >= 30%` thời lượng video).
- `POST /videos/{video_id}/thumbnail/upload-url` — `Auth`, `Owner`; lấy presigned URL upload ảnh bìa tùy chỉnh (khi video đã `PUBLISHED`).
- `PUT /videos/{video_id}/labels` — `Auth`, `Owner`; thay thế danh sách nhãn của video.
- `PUT /videos/{video_id}/like` & `DELETE /videos/{video_id}/like` — `Auth`; thích / bỏ thích video (idempotent).
- `PUT /videos/{video_id}/bookmark` & `DELETE /videos/{video_id}/bookmark` — `Auth`; lưu / bỏ lưu video (idempotent).
- `POST /videos/{video_id}/reports` — `Auth`; báo cáo video vi phạm (chặn tự report video của mình hoặc report trùng).
- `POST /videos/{video_id}/appeals` — `Auth`, `Owner`; gửi khiếu nại cho video ở trạng thái `REJECTED` (chặn tạo mới khi đang có đơn `OPEN`).
- `GET /videos/{video_id}/comments` — `Pagination`; lấy danh sách bình luận gốc của video.
- `POST /videos/{video_id}/comments` — `Auth`; tạo bình luận gốc hoặc trả lời bình luận gốc qua `parent_id` (tối đa 2 cấp).

### 6.4. Comments (`/api/v1/comments`) — 6 endpoints
- `GET /comments/{comment_id}/replies` — `Pagination`; lấy danh sách phản hồi của một bình luận gốc.
- `PATCH /comments/{comment_id}` — `Auth` (chỉ tác giả bình luận); chỉnh sửa nội dung.
- `DELETE /comments/{comment_id}` — `Auth` (tác giả hoặc `ADMIN`/`SUPER_ADMIN`); xóa mềm bình luận (nếu xóa bình luận gốc sẽ cascade xóa mềm các reply và cập nhật bộ đếm).
- `PUT /comments/{comment_id}/like` & `DELETE /comments/{comment_id}/like` — `Auth`; thích / bỏ thích bình luận (idempotent).
- `POST /comments/{comment_id}/reports` — `Auth`; báo cáo bình luận vi phạm.

### 6.5. Labels (`/api/v1/labels`) — 3 endpoints
- `GET /labels/` — `Search`, `Pagination`; danh sách nhãn sắp xếp theo tên.
- `GET /labels/{slug}` — Chi tiết nhãn theo `slug`.
- `GET /labels/{slug}/videos` — `Pagination`; danh sách video gắn nhãn (tuân theo quyền hiển thị `PUBLIC`/`Owner`).

### 6.6. Moderation (`/api/v1/mod`) — 17 endpoints
*(Tất cả `GET` cho phép `MODERATOR`, `ADMIN`, `SUPER_ADMIN`; các thao tác ghi `POST`/`PATCH`/`DELETE` chỉ dành riêng cho `MODERATOR`.)*
- **Video Queue (`/mod/videos`):**
  - `GET /mod/videos` — `Search`, `Filter` (`is_claimed`, `owner_id`, `visibility`), `Pagination`; hàng đợi video `PENDING_REVIEW`.
  - `GET /mod/videos/{video_id}` — Chi tiết video phục vụ kiểm duyệt (kèm `owner`, `claimed_by`).
  - `POST /mod/videos/{video_id}/claim` — Nhận khóa kiểm duyệt video (tránh hai Moderator xử lý trùng).
  - `POST /mod/videos/{video_id}/release` — Nhả video về lại hàng đợi chung.
  - `GET /mod/videos/{video_id}/moderation-reviews` — `Pagination`; lịch sử quyết định duyệt của video.
  - `POST /mod/videos/{video_id}/moderation-reviews` — Ra quyết định `APPROVE` (chuyển video sang `PUBLISHED`) hoặc `REJECT` (kèm `reject_reason`, chuyển video sang `REJECTED`), tự động nhả claim và ghi `AuditLog`.
- **Comment Moderation (`/mod/comments`):**
  - `GET /mod/comments` — `Search`, `Filter` (`status`, `violation_type`, `video_id`, `author_id`), `Pagination`.
  - `DELETE /mod/comments/{comment_id}` — Ẩn bình luận vi phạm (cascade reply + tự động chuyển các report `OPEN` liên quan sang `RESOLVED`).
- **Report Management (`/mod/reports`):**
  - `GET /mod/reports` — `Filter` (`status`, `violation_type`, `video_id`, `reporter_id`), `Pagination`.
  - `GET /mod/reports/{report_id}` — Chi tiết báo cáo video.
  - `PATCH /mod/reports/{report_id}` — Xử lý báo cáo đang `OPEN` sang `RESOLVED` hoặc `DISMISSED`.
- **Appeal Management (`/mod/appeals`):**
  - `GET /mod/appeals` — `Filter` (`status`, `video_id`, `appellant_id`, `moderator_id`), `Pagination`.
  - `GET /mod/appeals/{appeal_id}` — Chi tiết đơn khiếu nại.
  - `PATCH /mod/appeals/{appeal_id}` — Quyết định `APPROVED` (khôi phục video sang `PUBLISHED`) hoặc `REJECTED` (giữ `REJECTED`); **chặn Moderator tự xử lý khiếu nại trên video do chính mình từ chối trước đó**.
- **User Enforcement (`/mod/users`):**
  - `GET /mod/users/{user_id}` — `Pagination`; xem lịch sử vi phạm/xử phạt của một `USER`.
  - `POST /mod/users/{user_id}/warnings` — Gửi cảnh cáo vi phạm (tùy chọn gắn `video_id` hoặc `comment_id` của user đó) và gửi email thông báo qua Outbox.
  - `POST /mod/users/{user_id}/suspend` — Tạm đình chỉ quyền đăng video & bình luận (`duration_days` thuộc `3 | 7 | 14 | 30`, tự động cộng dồn nếu đang còn hiệu lực đình chỉ) và gửi email thông báo.

### 6.7. Admin (`/api/v1/admin`) — 13 endpoints
*(Yêu cầu quyền `ADMIN` hoặc `SUPER_ADMIN`.)*
- `GET /admin/dashboard/stats` — Thống kê tổng quan hệ thống (users, videos, hàng đợi report/appeal) và bảng hiệu suất thao tác của từng Moderator.
- `GET /admin/audit-logs` — `Filter` (`actor_id`, `actor_role`, `action`, `target_type`, `target_id`, `from_date`, `to_date`), `Pagination`.
- `GET /admin/users` — `Search`, `Filter` (`role`, `is_active`), `Pagination` (`ADMIN` không nhìn thấy `SUPER_ADMIN`).
- `GET /admin/users/{user_id}` — Xem chi tiết tài khoản quản trị.
- `PATCH /admin/users/{user_id}` — Cập nhật `role` (`USER` / `MODERATOR` / `ADMIN`) và `is_active`.
- `DELETE /admin/users/{user_id}` — Xóa mềm tài khoản, khóa active và thu hồi phiên đăng nhập.
- `DELETE /admin/videos/{video_id}` — Xóa video vi phạm khỏi storage (`raw/` & `hls/`), soft-delete và ghi `AuditLog(VIDEO_DELETED)`.
- `GET /admin/jobs` — `Filter` (`job_name`, `status`, `video_id`), `Pagination`.
- `GET /admin/jobs/{job_id}` — Chi tiết job kèm thông tin `video` và kết quả `ai_moderation` (nếu là job AI).
- `POST /admin/jobs/{job_id}/retry` — Đưa job `TRANSCODING`, `NSFW_MODERATING` hoặc `VIOLENCE_MODERATING` bị `FAILED` chạy lại qua Outbox (`202 Accepted`).
- `POST /admin/labels` — Tạo nhãn nội dung mới.
- `PATCH /admin/labels/{label_id}` — Cập nhật tên, slug, mô tả nhãn.
- `DELETE /admin/labels/{label_id}` — Xóa nhãn (dọn sạch liên kết `video_labels`).

---

## 7. Luồng Upload, Transcoding HLS & Playback

### Vòng đời trạng thái Video (`VideoStatus`)

```text
UPLOADING ──(complete-upload)──> TRANSCODING ──(video-worker)──> AI_MODERATING
                                      │                                │
                                   (lỗi)                  ┌────────────┼────────────┬───────────┐
                                      ▼                   ▼            ▼            ▼           ▼
                                    FAILED            PUBLISHED  PENDING_REVIEW  REJECTED     FAILED
                                                                       │            │
                                                                 (Mod review)  (Mod duyệt Appeal)
                                                                       ▼            ▼
                                                              PUBLISHED / REJECTED  PUBLISHED
```

### Luồng xử lý chi tiết

1. **Khởi tạo & Upload trực tiếp:** Client gọi `POST /api/v1/videos` -> nhận presigned PUT URL -> đẩy file trực tiếp lên Object Storage tại `raw/{video_id}/source.mp4` -> gọi `POST /api/v1/videos/{video_id}/complete-upload`.
2. **Transcoding HLS (tối đa 5 phút/video):** `video-worker` kiểm tra metadata bằng FFprobe, trích xuất ảnh bìa mặc định `hls/{video_id}/thumb.jpg` và mã hóa adaptive HLS với độ dài segment **6 giây** cho các profile tối đa `1080p`, `720p`, `480p` (hoặc giữ độ phân giải gốc nếu nhỏ hơn):
   - `hls/{video_id}/master.m3u8`
   - `hls/{video_id}/{resolution}p/index.m3u8`
   - `hls/{video_id}/{resolution}p/segment_XXXXX.ts`
3. **Phát video an toàn (Tokenized HLS Playback):**
   - Client gọi `GET /api/v1/videos/{video_id}/playback` để lấy `playback_url` đính kèm Playback JWT ngắn hạn.
   - Khi trình phát HLS tải `master.m3u8` và playlist con `{resolution}p/index.m3u8`, Backend kiểm tra quyền hiển thị + chữ ký token, sau đó tự động rewrite đường dẫn playlist con kèm token và rewrite từng `segment_XXXXX.ts` sang presigned download URL từ Object Storage (kèm `Cache-Control: private, no-store`).

---

## 8. Pipeline Kiểm duyệt Video bằng AI

Ngay khi `video-worker` hoàn tất transcode, video chuyển sang `AI_MODERATING` và hệ thống lập lịch đồng thời 2 pipeline độc lập trên cùng video gốc:

### 8.1. Nhánh NSFW (`nsfw-worker`)
- **Kiến trúc:** `ResNet50FCN` (backbone ResNet-50 kết hợp tầng phân loại tích chập + global average pooling).
- **Model version:** `resnet50_nsfw_v1` | **Batch size:** `32`.
- **Ngưỡng quyết định:** `REVIEW_THRESHOLD = 0.60`, `BLOCK_THRESHOLD = 0.98`.
- **Tiền xử lý & Gom bằng chứng:** Lọc bỏ các frame trùng lặp liên tiếp bằng **dHash** và **SSIM** trước khi chạy inference. Các frame có điểm `>= 0.60` được gom thành khoảng thời gian evidence với khoảng nối `MERGE_GAP_MS = 500`.

### 8.2. Nhánh Violence (`violence-worker`)
- **Kiến trúc:** `SlowFast R50` cài đặt thuần bằng `torch.nn` (2 nhánh Slow/Fast 3D CNN với kết nối ngang `FuseFastToSlow`, tương thích trực tiếp checkpoint mà không phụ thuộc package `pytorchvideo`).
- **Model version:** `slowfast_r50_violence_v1` | **Batch size:** `4`.
- **Ngưỡng quyết định:** `REVIEW_THRESHOLD = 0.20`, `BLOCK_THRESHOLD = 0.85`.
- **Cấu hình Clip & Gom bằng chứng:** `NUM_FRAMES = 32`, `SAMPLING_RATE = 2`, `STRIDE_FRAMES = 32`, `ALPHA = 4` (tương ứng cửa sổ 64 frame gốc), resize cạnh ngắn `256` và center crop `224`. Các clip có điểm `>= 0.20` được gộp evidence khi cách nhau không quá `MERGE_GAP_MS = 1000`.

### 8.3. Quy tắc tổng hợp kết quả hai nhánh
Mỗi nhánh lưu 1 dòng trong `ai_moderations` (`ALLOW`, `REVIEW`, `BLOCK`, hoặc `FAILED`) cùng các phân đoạn thời gian vi phạm (`start_time_ms`, `end_time_ms`, `max_score`) trong `ai_moderation_evidences`. Khi **cả hai nhánh** kết thúc (hoặc có nhánh thất bại hẳn sau khi hết retry):

1. Có ít nhất một nhánh `FAILED` -> Video chuyển sang **`FAILED`** (Admin có thể bấm Retry trên từng job lỗi).
2. Không có nhánh lỗi và có ít nhất một nhánh `BLOCK` -> Video chuyển sang **`REJECTED`**.
3. Không có `BLOCK` nhưng có ít nhất một nhánh `REVIEW` -> Video chuyển sang **`PENDING_REVIEW`** (đưa vào hàng đợi cho Moderator hậu kiểm).
4. Cả hai nhánh đều `ALLOW` -> Video tự động chuyển sang **`PUBLISHED`** và gán `published_at`.

---

## 9. Feed cá nhân hóa & Tracking hành vi

Hệ thống ghi nhận tương tác người dùng bất đồng bộ bằng Redis + Lua script nguyên tử để tránh nghẽn PostgreSQL khi có lưu lượng xem lớn, đồng thời phục vụ xếp hạng feed thời gian thực.

### 9.1. Sự kiện tracking & Trọng số điểm

| Hành động (`VideoTrackingActionType`) | Nguồn phát sinh | Điểm sở thích / xu hướng | Ghi chú |
| --- | --- | --- | --- |
| `VIEW` | `POST /api/v1/videos/{video_id}/view` | `1 + replay_count` *(khi qualified)* | Qualified khi `watch_time >= 30%` `video_duration_ms`; luôn ghi vào `user:seen:{user_id}`. |
| `LIKE` | `PUT /api/v1/videos/{video_id}/like` | `3` | Ghi sau khi commit DB; lỗi Redis được log và bỏ qua. |
| `COMMENT` | `POST /api/v1/videos/{video_id}/comments` | `5` | Ghi sau khi commit DB; lỗi Redis được log và bỏ qua. |
| `FOLLOW` | `PUT /api/v1/users/{user_id}/follow` | `8` | Ưu tiên `source_video_id` từ request body, nếu không có sẽ tự tìm video gần nhất của tác giả trong `user:seen:{user_id}`. |

### 9.2. Chỉ mục Redis & Đồng bộ dữ liệu

- **Deduplication & Hàng đợi:** `tracking:dedup:{event_id}` (TTL 1 giờ), `tracking:events` (queue ghi nhận), `tracking:processing` (hàng đợi tạm hỗ trợ crash recovery khi flush).
- **Lịch sử & Hồ sơ người dùng:** `user:seen:{user_id}` (Sorted Set, tối đa `200` video, TTL 3 ngày), `user:labels:{user_id}` (Sorted Set điểm sở thích theo nhãn, TTL 30 ngày).
- **Chỉ mục video & Xu hướng:** `video:stats:{video_id}` (Hash chứa `view`, `like`, `comment`, `follow`, `replay`, `owner_id`, `published_at`, `created_at`, `duration`, `labels`), `videos:latest` (tối đa `100`), `label:videos:{label_id}` (tối đa `50`), `trending:labels`.
- **Đồng bộ lifecycle:** `VideoFeedIndexService` cập nhật hoặc gỡ video/nhãn khỏi Redis khi video được xuất bản qua AI/Moderation/Appeal, đổi `visibility`, đổi `labels`, bị xóa bởi Owner/Admin, hoặc khi Admin xóa nhãn.
- **Background Cron (`web_worker.py`):**
  - `flush_video_tracking_events` (mỗi phút): Chuyển batch tối đa `500` event từ `tracking:events` sang `tracking:processing`, bỏ qua event lỗi, insert chống trùng (`ON CONFLICT DO NOTHING` theo `event_id`) vào bảng `video_tracking_logs` và cộng dồn `Video.view_count` cho các `VIEW` hợp lệ mới.
  - `decay_video_trending_labels` (00:00 hằng ngày): Nhân điểm `trending:labels` với `0.9` và xóa nhãn có điểm `< 0.1`.

### 9.3. Thuật toán chọn & xếp hạng feed (`VideoFeedService`)

1. Lấy ứng viên chưa nằm trong `user:seen:{user_id}` từ 3 nguồn: `interest` (theo top nhãn của user), `trending` (theo `trending:labels`), và `latest` (theo `videos:latest`).
2. Chấm điểm: `score = 0.6 * interest_score + 0.4 * popularity_score` (cả hai chuẩn hóa bằng `log1p`, `engagement` giảm dần theo tuổi video `0.9 ** age_days`).
3. Phân bổ tỷ lệ mặc định `50%` interest / `30%` trending / `20%` latest (tự bù từ nguồn khác nếu thiếu), trộn xen kẽ (interleave), sau đó lọc lại quyền hiển thị thực tế trong PostgreSQL (`get_feed_rows`) và cấp Playback JWT ngắn hạn cho từng item.

---

## 10. Kiểm thử & Quy chuẩn Mã nguồn

Bộ kiểm thử tự động gồm **102 test cases** chạy độc lập trên SQLite in-memory (dùng `@compiles(VECTOR, "sqlite")` trả `"TEXT"` trong `conftest.py`), `FakeStorageService` và `FakeRedisClient` (không yêu cầu bật PostgreSQL, Redis hay S3 khi chạy unit/API tests):

- **`tests/api/v1/`** — Bao phủ **81/82 HTTP operations**, xác thực phân quyền 4 vai trò (`USER`, `MODERATOR`, `ADMIN`, `SUPER_ADMIN`) và toàn bộ luồng nghiệp vụ:
  - `helpers.py`: Gom các tiện ích dùng chung như đăng ký/đăng nhập, tạo video, `set_user_role`, `set_video_status`, `publish_video`.
  - `test_api_contracts.py`: Contract test cho `/health`, tổng số operations trong `/openapi.json`, định dạng lỗi chuẩn (`AppException` & `422`) và so khớp tập keys thực tế với Pydantic DTO schemas (bao gồm `VideoViewResponse`, `VideoFeedResponse`).
  - `test_video_tracking_feed.py`: Kiểm thử `POST /videos/{video_id}/view` (validate, phân quyền, qualified/unqualified view, dedup), tracking từ `like`/`comment`/`follow` (cả `source_video_id` tường minh lẫn auto-resolve từ `user:seen`), `GET /videos/feed` (cold start, cá nhân hóa, loại video đã xem/private, kiểm tra playback token) và đồng bộ feed index khi đổi label/visibility hoặc xóa.
  - Các file còn lại (`test_auth.py`, `test_user*.py`, `test_video*.py`, `test_comment.py`, `test_label.py`, `test_moderation_*.py`, `test_admin_*.py`) kiểm tra đầy đủ CRUD, phân trang, ràng buộc nghiệp vụ và RBAC.
- **`tests/services/`** — Kiểm thử chuyên sâu logic service & pipeline nền:
  - `test_ai_moderation_pipeline.py`: Ma trận hợp nhất trạng thái AI moderation (NSFW & Violence), lưu trữ evidence, xử lý lỗi và tính idempotent khi nhận message trùng.
  - `test_video_tracking_pipeline.py`: Kiểm thử `VideoFeedIndexService` (trim index, giữ counter bằng `hsetnx`, remove label/video, nuốt `RedisError`), `VideoTrackingService` (giới hạn `user:seen`, `find_recent_video_by_owner`, hành vi lỗi Redis), `VideoTrackingFlushService` (crash recovery từ `tracking:processing`, bỏ qua event hỏng, dedup `event_id`, cộng `Video.view_count`), `decay_trending_labels` và các helper xếp hạng của `VideoFeedService`.
  - `test_video_embedding_search.py`: Kiểm thử `VideoEmbeddingService` (ghép text, `encode_query` + fallback, `sync_video` upsert/skip/delete stale/rollback), `VideoService.list_videos` (`keyword`, `hybrid`, fallback) và validate `search_mode` của `GET /api/v1/videos/`. *(Lưu ý: truy vấn `pgvector` `cosine_distance` và `ON CONFLICT DO UPDATE` cần integration test với PostgreSQL + `pgvector`.)*

```bash
cd backend

# Chạy toàn bộ test suite
uv run --no-sync pytest -q --tb=short

# Kiểm tra lint & định dạng mã nguồn theo CODING_STYLE.md
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
```
