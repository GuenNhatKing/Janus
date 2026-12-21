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
    - `POST videos` — Auth
    - `GET videos/{id}`
    - `PATCH videos/{id}` — Auth, Owner
    - `DELETE videos/{id}` — Auth, Owner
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
