# Backend Scripts

Thư mục chứa các script tiện ích phục vụ khởi tạo và seed dữ liệu cho backend Janus.

## Yêu cầu chung

- Chạy lệnh từ thư mục `backend/` (sử dụng `uv`).
- File `backend/.env` đã được cấu hình đúng (DB, storage, JWT, ...).
- Database đã chạy và đã migrate mới nhất.
- Các script gọi API (`super_admin.py`, `seed_videos.py`) yêu cầu backend API server đang chạy (mặc định `http://127.0.0.1:8000`).

> Thư mục `scripts/tmp/` đã nằm trong `.gitignore`, nên dữ liệu video/JSON/avatar tải về sẽ không bị commit.

---

## Danh sách script

### 1. `super_admin.py`

Tạo tài khoản `SUPER_ADMIN` đầu tiên của hệ thống (tương tác qua terminal):

1. Kiểm tra DB đã có `SUPER_ADMIN` hay chưa (nếu có rồi thì dừng).
2. Nhập `email`, `username`, `display_name`, `password` và `API base URL`.
3. Gọi `POST /api/v1/auth/register` để đăng ký tài khoản.
4. Nhập mã OTP gửi về email để xác thực qua `POST /api/v1/auth/email-verification/confirm`.
5. Nâng quyền tài khoản lên `UserRole.SUPER_ADMIN` trong DB.

**Cách chạy:**

```bash
uv run python -m scripts.super_admin
```

---

### 2. `seed_staff.py`

Tạo hoặc kích hoạt lại các tài khoản `ADMIN` phụ và `MODERATOR` với email ảo (tự động `is_active=True`, `is_email_verified=True`, không cần OTP). Ghi trực tiếp vào DB, **không** cần API server đang chạy.

- Username mặc định: `admin1`, `admin2`, ..., `moderator1`, `moderator2`, ...
- Email mặc định: `<username>@guennhatking.me`
- Nếu tài khoản đã tồn tại và bị khóa/xóa mềm/chưa verify/sai role (trừ `SUPER_ADMIN`), script sẽ tự kích hoạt lại và cập nhật role.

**Tham số CLI:**

| Tham số | Mặc định | Mô tả |
| --- | --- | --- |
| `--admins` | `2` | Số lượng tài khoản `ADMIN` phụ |
| `--moderators` | `3` | Số lượng tài khoản `MODERATOR` |
| `--email-domain` | `guennhatking.me` | Tên miền email ảo |
| `--password` | `JanusStaff123!` | Mật khẩu chung (phải hợp lệ theo `ValidPassword`) |
| `--dry-run` | `false` | Chỉ in danh sách sẽ tạo, không ghi DB |

**Cách chạy:**

```bash
# Xem trước danh sách
uv run python -m scripts.seed_staff --dry-run

# Tạo mặc định (2 admin, 3 moderator)
uv run python -m scripts.seed_staff

# Tùy chỉnh số lượng và domain
uv run python -m scripts.seed_staff --admins 1 --moderators 2 --email-domain example.com
```

---

### 3. `seed_videos.py`

Seed dữ liệu video hoàn chỉnh từ một file JSON và thư mục video cục bộ:

1. Đọc danh sách video từ file JSON (mặc định `scripts/tmp/videos_300_ratio.json`).
2. Tạo các `Label` trong DB nếu chưa tồn tại (áp dụng mapping tiếng Việt trong `LABEL_MAP`, nhãn lạ sẽ tự tạo slug/tên).
3. Tạo hoặc kích hoạt lại tài khoản tác giả (`UserRole.USER`, email ảo `<username>@<domain>`, tự active và verify email).
4. Tải avatar của từng tác giả về `--avatars-dir` (tái sử dụng file đã tải nếu còn hợp lệ; hỗ trợ `jpg`, `png`, `webp`).
5. Đăng nhập qua `POST /api/v1/auth/login` và upload avatar lên storage qua:
   - `POST /api/v1/users/me/avatar/upload-url`
   - `PUT <presigned upload_url>`
   - `POST /api/v1/users/me/avatar/complete-upload`
6. Upload video lên storage qua API:
   - Bỏ qua video trùng `(owner_id, caption)` đã tồn tại (trừ khi bật `--no-skip-existing`).
   - Nếu có video đang ở trạng thái `UPLOADING`, tự gọi renew upload URL để tải tiếp (`RESUME`).
   - Với video mới: `POST /api/v1/videos/` → renew URL qua `POST /api/v1/videos/{video_id}/upload-url` → `PUT <presigned upload_url>` → gán label (`PUT /api/v1/videos/{video_id}/labels`) → hoàn tất (`POST /api/v1/videos/{video_id}/complete-upload`).

#### Cấu hình file dữ liệu để chạy

Đặt dữ liệu trong `backend/scripts/tmp/` (hoặc trỏ đường dẫn khác bằng `--json-path` và `--avatars-dir`):

```text
backend/scripts/tmp/
├── videos_300_ratio.json      # File metadata JSON (mặc định)
├── videos_300_ratio/          # Thư mục chứa file .mp4
│   ├── 7600591128836017415.mp4
│   └── ...
└── avatars/                   # Tự động tạo để cache avatar tải về
    ├── congnghebandangenz.jpg
    └── ...
```

File JSON phải là một mảng (`list`), mỗi phần tử gồm các trường script sử dụng:

```json
[
  {
    "id": "7600591128836017415",
    "filePath": "videos_300_ratio/7600591128836017415.mp4",
    "label": "congnghe",
    "title": "Công nghệ sản xuất ô tô tự động tại Trung Quốc",
    "desc": "Mô tả video...",
    "hashtags": ["congnghe", "robot"],
    "author": {
      "username": "congnghebandan.genz",
      "nickname": "Vi Mạch & AI",
      "avatar": "https://..."
    }
  }
]
```

**Lưu ý:**

- `filePath` được tính **tương đối so với thư mục chứa file JSON** (ví dụ JSON ở `scripts/tmp/data.json` và `filePath` là `videos/a.mp4` → script tìm `scripts/tmp/videos/a.mp4`).
- `author.username` sẽ được bỏ ký tự đặc biệt, chuyển chữ thường và cắt theo `USERNAME_MAX_LENGTH`; nếu hai tác giả trùng username sau chuẩn hóa, script sẽ báo lỗi.
- `author.nickname` sẽ được chuẩn hóa theo `ValidDisplayName` (chỉ giữ chữ cái và khoảng trắng; thay `&` bằng ` và `).
- `title` dùng làm `caption` (cắt theo `VIDEO_CAPTION_MAX_LENGTH`); `desc` + `hashtags` ghép thành `description`.
- `label` đang map sẵn trong `LABEL_MAP`: `congnghe`, `dance`, `dulich`, `gaming`, `learnontiktok` (→ `hoctap`), `nauan`, `thoitrang`.

#### Tham số CLI

| Tham số | Mặc định | Mô tả |
| --- | --- | --- |
| `--api-url` | `http://127.0.0.1:8000` | Base URL của backend API |
| `--json-path` | `scripts/tmp/videos_300_ratio.json` | Đường dẫn file JSON metadata |
| `--avatars-dir` | `scripts/tmp/avatars` | Thư mục lưu/cache ảnh đại diện |
| `--email-domain` | `guennhatking.me` | Tên miền email ảo cho tác giả |
| `--password` | `JanusSeed123!` | Mật khẩu chung cho các tài khoản tác giả |
| `--offset` | `0` | Vị trí bắt đầu trong danh sách video |
| `--limit` | `None` (tất cả) | Số lượng video tối đa cần xử lý |
| `--concurrency` | `3` | Số video upload đồng thời |
| `--no-skip-existing` | `false` | Không bỏ qua video trùng caption đã tồn tại |
| `--skip-avatars` | `false` | Bỏ qua bước tải và upload avatar |
| `--refresh-avatars` | `false` | Upload lại avatar ngay cả khi user đã có avatar nội bộ |
| `--redownload-avatars` | `false` | Tải lại avatar từ URL nguồn dù file đã có cục bộ |
| `--dry-run` | `false` | Chỉ kiểm tra file thiếu, nhãn, tác giả; không ghi DB/gọi API |

#### Ví dụ chạy

```bash
# 1. Kiểm tra dữ liệu trước khi seed
uv run python -m scripts.seed_videos --dry-run

# 2. Thử upload 5 video đầu tiên
uv run python -m scripts.seed_videos --offset 0 --limit 5

# 3. Seed toàn bộ với 4 luồng đồng thời
uv run python -m scripts.seed_videos --concurrency 4

# 4. Seed bằng file JSON khác và bỏ qua avatar
uv run python -m scripts.seed_videos \
  --json-path scripts/tmp/custom_videos.json \
  --skip-avatars
```
