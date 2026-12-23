## Backend API

### Quy ước

- **Auth**: Yêu cầu đăng nhập.
- **Owner**: Chỉ chủ sở hữu tài nguyên.
- **Admin**: Yêu cầu quyền quản trị.
- **Pagination**: Hỗ trợ phân trang.
- **Search**: Tìm kiếm.
- **Filter**: Lọc dữ liệu.

### API Endpoint (Base URL: `/api/v1`)

1. **Auth**
    - `POST auth/register`
    - `POST auth/login`
    - `POST auth/logout` — Auth
    - `POST auth/refresh`
    - `POST auth/change-password` — Auth

2. **User**
    - `GET users` — Search, Pagination
    - `GET users/me` — Auth
    - `PATCH users/me` — Auth
    - `GET users/{id}`
    - `GET users/{id}/videos` — Search, Filter, Pagination
    - `GET users/{id}/followings` — Pagination
    - `GET users/{id}/followers` — Pagination
    - `PUT users/{id}/follow` — Auth
    - `DELETE users/{id}/follow` — Auth
    - `GET users/me/liked-videos` — Auth, Pagination
    - `GET users/me/bookmarks` — Auth, Pagination
    - `GET users/me/reports` — Auth, Pagination
    - `GET users/me/appeals` — Auth, Pagination

3. **Video**
    - `GET videos` — Search, Filter, Pagination
    - `POST videos` — Auth; tạo video và nhận presigned upload URL
    - `POST videos/{id}/upload-url` — Auth, Owner; cấp lại presigned upload URL
    - `POST videos/{id}/complete-upload` — Auth, Owner; xác nhận upload hoàn tất
    - `GET videos/{id}`
    - `PATCH videos/{id}` — Auth, Owner
    - `DELETE videos/{id}` — Auth, Owner
    - `GET videos/{id}/playback` — Lấy playback URL và token
    - `GET videos/{id}/hls/{playlist_path}` — Lấy HLS playlist
    - `POST videos/{id}/thumbnail/upload-url` — Auth, Owner
    - `PUT videos/{id}/labels` — Auth, Owner
    - `PUT videos/{id}/like` — Auth
    - `DELETE videos/{id}/like` — Auth
    - `PUT videos/{id}/bookmark` — Auth
    - `DELETE videos/{id}/bookmark` — Auth
    - `POST videos/{id}/reports` — Auth
    - `POST videos/{id}/appeals` — Auth, Owner

4. **Comment**
    - `GET videos/{id}/comments` — Pagination
    - `POST videos/{id}/comments` — Auth *(Hỗ trợ bình luận gốc và trả lời thông qua `parent_id`)*
    - `GET comments/{id}/replies` — Pagination
    - `PATCH comments/{id}` — Auth, Author
    - `DELETE comments/{id}` — Auth, Author/Admin
    - `PUT comments/{id}/like` — Auth
    - `DELETE comments/{id}/like` — Auth
    - `POST comments/{id}/reports` — Auth

5. **Label**
    - `GET labels` — Search, Pagination
    - `GET labels/{slug}`
    - `GET labels/{slug}/videos` — Pagination

6. **Moderator** *(Auth; GET cho Moderator/Admin/Super Admin, thao tác ghi chỉ Moderator)*
    - **Moderation Queue & Video Review**
        - `GET mod/videos` — Search, Filter, Pagination
        - `GET mod/videos/{id}`
        - `POST mod/videos/{id}/claim` — Nhận duyệt video (tránh 2 Mod duyệt trùng)
        - `POST mod/videos/{id}/release` — Nhả video khỏi hàng đợi nếu không duyệt nữa
        - `GET mod/videos/{id}/moderation-reviews` — Pagination
        - `POST mod/videos/{id}/moderation-reviews` — Duyệt / Từ chối
    - **Comment Moderation**
        - `GET mod/comments` — Search, Filter, Pagination *(Lọc comment bị report)*
        - `DELETE mod/comments/{id}` — Ẩn/Xóa comment vi phạm
    - **Report Management**
        - `GET mod/reports` — Filter (`status`, `violation_type`, `video_id`, `reporter_id`), Pagination
        - `GET mod/reports/{id}`
        - `PATCH mod/reports/{id}` — Moderator: Update status (`RESOLVED` / `DISMISSED`), chỉ xử lý report `OPEN`
    - **Appeal Management**
        - `GET mod/appeals` — Filter (`status`, `video_id`, `appellant_id`, `moderator_id`), Pagination
        - `GET mod/appeals/{id}`
        - `PATCH mod/appeals/{id}` — Moderator: Approve (`APPROVED`) / Reject (`REJECTED`), chỉ xử lý appeal `OPEN`; chặn Mod tự duyệt appeal của video do chính mình từ chối trước đó
    - **User Enforcement**
        - `GET mod/users/{id}` — Xem lịch sử vi phạm của user
        - `POST mod/users/{id}/warnings` — Gửi cảnh cáo vi phạm
        - `POST mod/users/{id}/suspend` — Tạm khóa quyền đăng bài/bình luận có thời hạn

7. **Admin** *(Tất cả endpoint: Auth, Admin)*
    - **User & Role Management**
        - `GET admin/users` — Search, Filter, Pagination
        - `GET admin/users/{id}`
        - `PATCH admin/users/{id}` — Update role (`User`/`Moderator`/`Admin`), `is_active`
        - `DELETE admin/users/{id}` — Soft delete
    - **Label Management**
        - `POST admin/labels`
        - `PATCH admin/labels/{id}`
        - `DELETE admin/labels/{id}`
    - **System & Job Management**
        - `GET admin/jobs` — Filter, Pagination
        - `GET admin/jobs/{id}`
        - `POST admin/jobs/{id}/retry`
    - **Monitoring & Audit**
        - `GET admin/dashboard/stats` — Thống kê tổng quan & hiệu suất duyệt của Mod
        - `GET admin/audit-logs` — Filter, Pagination *(Nhật ký thao tác của Mod & Admin)*


---

## Video Upload & Processing

### Upload flow

1. Client gọi `POST /api/v1/videos` để tạo video và nhận presigned URL.
2. Client upload file trực tiếp lên S3-compatible Object Storage theo object key `raw/{video_id}/source.mp4`.
3. Client gọi `POST /api/v1/videos/{video_id}/complete-upload` để xác nhận upload.
4. Backend tạo job transcoding và Outbox event. Dispatcher đưa job vào Redis queue để `video-worker` xử lý.
5. `video-worker` tải source video, đọc metadata bằng FFprobe, tạo thumbnail và encode HLS bằng FFmpeg.
6. Khi transcoding thành công, backend lưu metadata video, chuyển trạng thái sang `AI_MODERATING` và tạo hai AI moderation jobs.

Video duration tối đa hiện tại là 5 phút.

### HLS output

Các object được lưu dưới prefix `hls/{video_id}/`:

- `thumb.jpg`: Thumbnail được trích xuất tự động.
- `master.m3u8`: Master playlist.
- `{resolution}p/index.m3u8`: Playlist theo từng profile.
- `{resolution}p/segment_XXXXX.ts`: HLS segments.

Hệ thống tạo segment dài 6 giây và các profile tối đa 1080p, 720p, 480p tùy theo độ phân giải source; đồng thời giữ native resolution nếu cần. Playback sử dụng token và các endpoint playback/HLS ở phần Video.

---

## AI Video Moderation

Sau khi transcoding thành công, hai pipeline NSFW và Violence được chạy độc lập trên cùng source video. Mỗi pipeline có worker, Redis queue, model version và threshold riêng.

### Worker architecture

| Worker | Queue | Trách nhiệm |
| --- | --- | --- |
| `dispatcher` | `janus:outbox:queue` | Đọc Outbox events và enqueue job vào worker tương ứng. |
| `video-worker` | `janus:video:queue` | Transcoding video và khởi tạo hai AI moderation jobs. |
| `nsfw-worker` | `janus:nsfw:queue` | Phân tích nội dung NSFW. |
| `violence-worker` | `janus:violence:queue` | Phân tích nội dung bạo lực. |

Hai AI workers tải checkpoint và khởi tạo model ở startup, sau đó tái sử dụng model cho các jobs. Source video được tải về để inference và thư mục tạm được dọn sau khi xử lý. Các jobs sử dụng retry của ARQ; việc xử lý delivery trùng được thiết kế idempotent.

### NSFW pipeline

- **Model:** ResNet50FCN, backbone ResNet-50 và classification head dạng convolution.
- **Model version:** `resnet50_nsfw_v1`.
- **Review threshold:** `0.60`.
- **Block threshold:** `0.98`.
- **Batch size:** `32`.
- Trước inference, frame được lọc bằng difference hash (dHash) và Structural Similarity (SSIM) để giảm các frame tương tự.
- Frame có xác suất NSFW từ Review threshold trở lên được gom thành evidence. Khoảng cách gộp dùng `MERGE_GAP_MS = 500`, được quy đổi theo FPS và chuỗi frame sau lọc.

### Violence pipeline

- **Model:** SlowFast R50, được dựng bằng `torch.nn`; không phụ thuộc `pytorchvideo` để khởi tạo kiến trúc.
- **Model version:** `slowfast_r50_violence_v1`.
- **Review threshold:** `0.15`.
- **Block threshold:** `0.85`.
- **Batch size:** `4`.
- **Clip configuration:** `NUM_FRAMES = 32`, `SAMPLING_RATE = 2`, `STRIDE_FRAMES = 32`, `ALPHA = 4` (clip length tương ứng 64 frame gốc).
- Frame được resize theo short side 256 và center crop 224 trước khi tạo Slow/Fast pathways.
- Clip có xác suất Violence từ Review threshold trở lên được ghi nhận làm evidence. Các clip được gộp khi khoảng cách giữa chúng không quá `MERGE_GAP_MS = 1000`.

### Kết quả và trạng thái video

Mỗi pipeline trả về một trong ba kết quả:

- `ALLOW`: Điểm tối đa thấp hơn Review threshold.
- `REVIEW`: Điểm tối đa đạt Review threshold nhưng thấp hơn Block threshold.
- `BLOCK`: Điểm tối đa đạt Block threshold.

Video chỉ kết thúc AI moderation khi cả hai pipeline đã có kết quả cuối cùng. Trạng thái video được tổng hợp theo thứ tự ưu tiên:

1. Nếu một pipeline thất bại sau khi hết retry, video chuyển sang `FAILED`.
2. Nếu không có pipeline thất bại và có ít nhất một kết quả `BLOCK`, video chuyển sang `REJECTED`.
3. Nếu không có `BLOCK` nhưng có ít nhất một kết quả `REVIEW`, video chuyển sang `PENDING_REVIEW`.
4. Chỉ khi cả hai pipeline đều `ALLOW`, video mới chuyển sang `PUBLISHED`.

### Database và moderation evidence

- `ai_moderations` lưu kết quả theo video, category và model version; bao gồm status, max score, review threshold và block threshold.
- `ai_moderation_evidences` lưu các khoảng thời gian được đánh dấu: `start_time_ms`, `end_time_ms` và `max_score`.
- Mỗi evidence liên kết với một bản ghi `ai_moderations`. Evidence của NSFW biểu diễn khoảng frame được đánh dấu; evidence của Violence biểu diễn khoảng clip được đánh dấu.
- Evidence hiện được lưu dưới dạng time range và score, không phải ảnh frame hoặc file video clip được trích xuất riêng.

### Model checkpoints

Đặt checkpoint tại `backend/src/model-weights/` trước khi build backend image:

| Pipeline | Checkpoint |
| --- | --- |
| NSFW | `resnet50_nsfw_best.pth` |
| Violence | `slowfast_r50_violence_best.pth` |

Thư mục `model-weights/` được Git ignore và checkpoint không được commit vào repository. Runtime tìm checkpoint tại `src/model-weights/`. Backend image cần có các file checkpoint này để hai AI workers khởi động thành công.
