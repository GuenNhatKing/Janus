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
├── compose.web.yaml      # Nhóm Web (redis, backend, frontend)
└── compose.workers.yaml  # Nhóm Workers (dispatcher, email, video, nsfw, violence, embedding)
```

## Khởi chạy nhanh

Chạy toàn bộ hệ thống:

```bash
docker compose up --build -d
```

Chạy tách riêng 2 nhóm:

```bash
# Nhóm Web (redis, backend, frontend)
docker compose -f compose.web.yaml up --build -d

# Nhóm Workers (cùng máy, tự kết nối redis://redis:6379)
docker compose -f compose.workers.yaml up --build -d

# Nhóm Workers trỏ tới Redis ở máy/server khác
REDIS_URL=redis://<redis-host>:6379 docker compose -f compose.workers.yaml up --build -d
```

> Khi chạy workers ở máy khác, mở bind Redis ở máy chạy web bằng `REDIS_BIND_ADDRESS=0.0.0.0 docker compose -f compose.web.yaml up -d` (nhớ giới hạn firewall/network nội bộ).

- **Frontend:** http://localhost:3000
- **Backend Swagger UI:** http://localhost:8000/docs

## Tài liệu chi tiết

- [Backend Documentation (`backend/README.md`)](./backend/README.md) — Kiến trúc, cấu hình `.env` & model weights, danh mục API endpoints, pipeline HLS/AI và hướng dẫn chạy test.
- [Backend Coding Style (`backend/CODING_STYLE.md`)](./backend/CODING_STYLE.md) — Quy chuẩn mã nguồn Backend.
