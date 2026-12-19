## Backend API
### Quy ước:

- Auth: Yêu cầu đăng nhập. 
- Owner: Chỉ chủ sở hữu tài nguyên. 
- Admin: Yêu cầu quyền quản trị. 
- Pagination: Hỗ trợ phân trang. 
- Search: Tìm kiếm. 
- Filter: Lọc dữ liệu.

### API Endpoint (Base URL: /api/v1)

1. Auth
    - POST auth/register
    - POST auth/login
    - POST auth/logout — Auth
    - POST auth/refresh
    - POST auth/change-password — Auth

2. User 
    - GET users — Search, Filter, Pagination
    - GET users/me — Auth
    - PATCH users/me — Auth
    - GET users/{id}
    - GET users/{id}/videos — Search, Filter, Pagination
    - GET users/{id}/followings — Pagination
    - GET users/{id}/followers — Pagination
    - PUT users/{id}/follow — Auth
    - DELETE users/{id}/follow — Auth
    - GET users/me/liked-videos — Auth, Pagination
    - GET users/me/bookmarks — Auth, Pagination
    - GET users/me/reports — Auth, Pagination
    - GET users/me/appeals — Auth, Pagination

3. Video
    - GET videos — Search, Filter, Pagination
    - POST videos — Auth
    - GET videos/{id}
    - PATCH videos/{id} — Auth, Owner
    - DELETE videos/{id} — Auth, Owner
    - PUT videos/{id}/labels — Auth, Owner
    - PUT videos/{id}/like — Auth
    - DELETE videos/{id}/like — Auth
    - PUT videos/{id}/bookmark — Auth
    - DELETE videos/{id}/bookmark — Auth
    - POST videos/{id}/reports — Auth
    - POST videos/{id}/appeals — Auth, Owner

4. Comment
    - GET videos/{id}/comments — Pagination
    - POST videos/{id}/comments — Auth *(Hỗ trợ bình luận gốc và trả lời thông qua `parent_id`)*
    - GET comments/{id}/replies — Pagination
    - PATCH comments/{id} — Auth, Author
    - DELETE comments/{id} — Auth, Author/Admin
    - PUT comments/{id}/like — Auth
    - DELETE comments/{id}/like — Auth

5. Label
    - GET labels — Search, Pagination
    - GET labels/{slug}
    - GET labels/{slug}/videos — Pagination

6. Admin *(Tất cả endpoint Auth, Admin)*
    - **User Management**
        - GET admin/users — Search, Filter, Pagination
        - GET admin/users/{id}
        - PATCH admin/users/{id} — Update role, is_active
        - DELETE admin/users/{id} — Soft delete
    - **Video Management**
        - GET admin/videos — Search, Filter, Pagination
        - GET admin/videos/{id}
        - GET admin/videos/{id}/moderation-reviews — Pagination
        - POST admin/videos/{id}/moderation-reviews
    - **Report Management**
        - GET admin/reports — Filter, Pagination
        - GET admin/reports/{id}
        - PATCH admin/reports/{id} — Update status
    - **Appeal Management**
        - GET admin/appeals — Filter, Pagination
        - GET admin/appeals/{id}
        - PATCH admin/appeals/{id} — Approve/Reject
    - **Label Management**
        - POST admin/labels
        - PATCH admin/labels/{id}
        - DELETE admin/labels/{id}
    - **Job Management**
        - GET admin/jobs — Filter, Pagination
        - GET admin/jobs/{id}
        - POST admin/jobs/{id}/retry
