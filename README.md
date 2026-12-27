# Janus

**Janus** là nền tảng chia sẻ video tích hợp chuyển mã phát trực tuyến **HLS**, kiểm duyệt nội dung tự động bằng AI (**NSFW** & **Violence**) và hệ thống hậu kiểm, quản trị theo vai trò.

## Chức năng chính

- **Người dùng & Xã hội:** Đăng ký/xác thực Email OTP, quản lý hồ sơ, theo dõi người dùng, thích/lưu video, bình luận 2 cấp và gửi báo cáo hoặc khiếu nại.
- **Upload & Phát Video HLS:** Tải video trực tiếp lên Object Storage, tự động tạo thumbnail, chuyển mã HLS đa độ phân giải và phát video có bảo vệ bằng token.
- **Feed cá nhân hóa & Tracking:** Ghi nhận hành vi xem/tương tác (`VIEW`, `LIKE`, `COMMENT`, `FOLLOW`) qua Redis/Lua script, flush định kỳ vào PostgreSQL và xếp hạng feed cá nhân hóa theo sở thích, xu hướng và video mới nhất.
- **Tìm kiếm Hybrid (Keyword + Semantic):** Kết hợp tìm kiếm từ khóa và vector embedding `BAAI/bge-m3` (`pgvector`) qua `search_mode=hybrid`, tự động fallback về tìm kiếm từ khóa nếu encoder lỗi.
- **Kiểm duyệt AI tự động:** Phân tích song song nội dung nhạy cảm (NSFW) và bạo lực (Violence) trên background workers để tự động xuất bản, chuyển hậu kiểm hoặc từ chối video kèm mốc thời gian bằng chứng.
- **Hậu kiểm & Quản trị (RBAC):** Hàng đợi kiểm duyệt video/bình luận/report/appeal và cảnh cáo/đình chỉ người dùng cho **Moderator**; thống kê dashboard, quản lý tài khoản, nhãn, background jobs và nhật ký hệ thống cho **Admin**.

## Cấu trúc dự án

```text
Janus/
├── backend/              # FastAPI REST API, AI pipelines, ARQ workers, Alembic & Pytest
├── frontend/             # Ứng dụng Web Next.js
├── compose.yaml          # Khởi chạy toàn bộ hệ thống (include web + workers)
├── compose_web.yaml      # Nhóm Web 24/7 (redis, backend, web-worker, email-worker, frontend)
└── compose_workers.yaml  # Nhóm Workers nặng (worker-redis, dispatcher, video, nsfw, violence, embedding)
```

## Khởi chạy nhanh

Chạy toàn bộ hệ thống:

```bash
docker compose up --build -d
```

Chạy tách riêng nhóm Web (24/7) và nhiều máy Workers nặng (không cần mở port Redis Web):

```bash
# Máy Web 24/7 (redis, backend, web-worker, email-worker, frontend)
docker compose -f compose_web.yaml up --build -d

# Máy Worker đầy đủ (tự dùng worker-redis nội bộ, chỉ cần kết nối PostgreSQL + S3)
docker compose -f compose_workers.yaml up --build -d

# Máy Worker phụ chỉ chạy AI Moderation (NSFW & Violence)
docker compose -f compose_workers.yaml up --build -d worker-redis dispatcher nsfw-worker violence-worker
```

> Mỗi máy worker tự chạy `worker-redis` riêng. `dispatcher` chỉ nhận đúng loại task của worker đang sống trên máy đó (kiểm tra `:health-check` của ARQ) và giới hạn số job kéo về theo slot trống (`WORKER_HEAVY_QUEUE_MAX_DEPTH`, mặc định `1`), giúp nhiều máy chia tải đều qua PostgreSQL.

- **Frontend:** http://localhost:3000
- **Backend Swagger UI:** http://localhost:8000/docs

## Kiểm thử E2E (Playwright)

Các bài kiểm thử trình duyệt nằm trong `frontend/tests/e2e` và chạy Vite frontend tự động. Bộ test gồm 14 kịch bản:

- Feed khách, tìm kiếm video, chặn truy cập trang upload khi chưa đăng nhập.
- Đăng ký/validation/đi tới xác thực OTP, đăng nhập/đăng xuất và validation đăng nhập.
- Người dùng thích/lưu video, bình luận và gửi báo cáo video.
- Upload từ chối tệp không phải MP4 và metadata vượt giới hạn.
- Moderator nhận/nhả video, duyệt hoặc từ chối (bắt buộc có lý do), xử lý báo cáo và quyết định khiếu nại.

API `/api/v1` được mock trong các bài test; không cần backend, database, SMTP, S3 hoặc tài khoản test. Chạy từ thư mục gốc:

```bash
cd frontend
npm install
npx playwright install chromium
npm run e2e
```

Chạy browser ở chế độ debug bằng Playwright Inspector, hoặc chỉ chạy một luồng:

```bash
npm run e2e -- --debug
npm run e2e -- --debug -g "moderator can approve"
```

Xem báo cáo HTML gần nhất bằng `npm run e2e:report`. Kết quả được lưu trong `frontend/playwright-report/`; trace và screenshot khi test lỗi nằm trong `frontend/test-results/`.

## Kiểm thử hiệu năng

Bộ benchmark Locust cho API, upload, transcoding/AI và phát video HLS nằm trong [perf/README.md](./perf/README.md), kèm kết quả baseline mới nhất. Kiểm thử domain công khai yêu cầu xác nhận quyền truy cập và có giới hạn tải an toàn.

## Tài liệu chi tiết

- [Backend Documentation (`backend/README.md`)](./backend/README.md) — Kiến trúc, cấu hình `.env` & model weights, danh mục API endpoints, pipeline HLS/AI và hướng dẫn chạy test.
- [Backend Coding Style (`backend/CODING_STYLE.md`)](./backend/CODING_STYLE.md) — Quy chuẩn mã nguồn Backend.
