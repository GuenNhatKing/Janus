# Frontend Coding Style

Tài liệu này quy định kiến trúc, cấu trúc thư mục, chuẩn TypeScript/React, Tailwind CSS v4, xác thực dữ liệu bằng Zod và quy ước gọi API cho **Janus Frontend**.

## Stack

- Vite 8 + React 19 + TypeScript 6 (`strict`, `verbatimModuleSyntax`, `erasableSyntaxOnly`)
- TanStack Router (File-based Routing tại `src/routes/`, tự sinh `src/routeTree.gen.ts`)
- TanStack Query v5
- Axios
- Zod
- Tailwind CSS v4 (`@tailwindcss/vite`, bảng token **Obsidian Rose**)
- Lucide React
- `hls.js`

## Cấu trúc thư mục

```text
frontend/src/
├── main.tsx                # Khởi tạo React Root, QueryClientProvider, RouterProvider
├── routeTree.gen.ts        # File tự sinh bởi @tanstack/router-plugin (không sửa tay)
├── styles/
│   └── app.css             # File CSS duy nhất: @import "tailwindcss"; + @theme Obsidian Rose tokens
├── lib/                    # Hạ tầng dùng chung toàn cục
│   ├── api-client.ts       # Axios instance, Refresh Token Rotation, typed wrappers, Presigned PUT
│   ├── api-error.ts        # Chuẩn hóa lỗi { detail } / 422 field errors / 429 Retry-After
│   ├── query-client.ts     # Cấu hình TanStack QueryClient mặc định
│   ├── schemas.ts          # Zod base schemas khớp backend/src/app/core/validator.py
│   ├── use-zod-form.ts     # Hook quản lý state form + parse Zod trước khi submit
│   ├── cn.ts               # Ghép class Tailwind gọn sạch
│   ├── enum-labels.ts      # Enum constants (`as const`) + nhãn tiếng Việt & tone badge
│   ├── format.ts           # Định dạng ngày giờ, lượt xem, dung lượng, thời lượng mm:ss
│   └── storage-url.ts      # Giải quyết URL thumbnail (VITE_STORAGE_PUBLIC_URL + fallback)
├── components/
│   ├── ui/                 # UI Primitives thuần Tailwind v4 (Button, Input, DataTable, Modal, Tabs...)
│   ├── layout/             # MainLayout, SideNav, TopBar, MobileBottomNav, ReadOnlyRoleBanner
│   └── shared/             # Avatar, UserIdentity, HlsVideoPlayer, VideoThumbnailCard, AuthPromptModal
├── features/
│   └── <domain>/           # auth, users, videos, comments, labels, moderation, admin
│       ├── api.ts          # Hàm gọi API thuần qua lib/api-client.ts
│       ├── schemas.ts      # Zod schemas riêng của feature (tái sử dụng từ lib/schemas.ts)
│       ├── hooks.ts        # Query Key Factory + TanStack Query/Mutation hooks
│       ├── types.ts        # TypeScript DTO interfaces khớp backend/src/app/schemas/
│       └── components/     # Components gắn với nghiệp vụ domain
└── routes/                 # File-based routes của @tanstack/react-router
```

## Phân tách trách nhiệm 4 lớp

- `routes/`: Chỉ khai báo route (`createFileRoute`), `validateSearch` (bằng Zod), `beforeLoad` (kiểm tra auth/role) và ghép các component từ `features/`. Không gọi `axios` trực tiếp hoặc viết form/logic nghiệp vụ dài trong file route.
- `features/<domain>/`: Chứa DTO types, Zod schemas, hàm API, Query Key Factory, hooks và components nghiệp vụ.
- `components/ui/` & `components/shared/`: UI phi nghiệp vụ hoặc dùng chéo giữa nhiều features. Không import ngược từ `features/*` (tránh vòng lặp phụ thuộc).
- `lib/`: Hạ tầng dùng chung toàn cục.

## TypeScript & Đặt tên

- Không dùng từ khóa `enum` của TypeScript (`erasableSyntaxOnly: true`). Bắt buộc dùng object `as const` kèm union type.
- Mọi import chỉ dùng cho kiểu dữ liệu bắt buộc dùng `import type { ... }` (`verbatimModuleSyntax: true`).
- Cấm dùng `any`; khai báo kiểu chính xác khớp Pydantic schemas của Backend.
- Tên file component: `PascalCase.tsx` (ngoại trừ `src/routes/` theo quy ước của TanStack Router).
- Tên file tiện ích/hook/api/schema: `kebab-case.ts`.
- Mã nguồn (biến, hàm, type, hằng số) dùng **tiếng Anh**; toàn bộ text UI, placeholder, aria-label và thông báo lỗi dùng **tiếng Việt**.
- Giữ comment tối giản: code phải tự giải thích qua tên biến/hàm rõ nghĩa. Chỉ viết comment ngắn khi cần giải thích ràng buộc đặc thù (ví dụ: mutex refresh token, vòng đời `Hls` MSE, luật nghiệp vụ Moderator).

## Tailwind CSS v4 & Design Tokens ("Obsidian Rose")

- Chỉ duy trì **duy nhất 1 file CSS** là `src/styles/app.css`. Không tạo các file `.css` riêng cho từng trang.
- Chỉ dùng token màu từ `@theme` (`bg-canvas`, `bg-stage`, `bg-subtle`, `bg-surface-1`, `bg-surface-2`, `bg-surface-3`, `border-subtle`, `border-strong`, `text-primary`, `text-secondary`, `text-muted`, `bg-brand`, `text-accent`, `text-success`, `text-warning`, `text-danger`, `text-info`).
- Không hardcode mã màu hex/rgb rời rạc trong component.
- Tránh dùng inline `style={{ ... }}` ngoại trừ các giá trị biến thiên runtime (như `width: `${progress}%``).

## Xác thực dữ liệu với Zod

- Mọi Form và `validateSearch` trên route phải xác thực qua **Zod schema** trước khi gửi request tới Backend.
- Các quy tắc cơ sở (`email`, `username`, `displayName`, `password`, `otp`, `uuid`, `caption`, file upload) đặt 1 lần tại `src/lib/schemas.ts`, khớp với `backend/src/app/core/validator.py` và `constants.py`.
- Khi Backend trả lỗi `422`, `normalizeApiError` ánh xạ `loc` về từng trường form để hiển thị chung với lỗi Zod qua `useZodForm`.

## Gọi API, Chống lặp code (DRY) & TanStack Query

- Chỉ gọi HTTP qua `src/lib/api-client.ts` (`apiGet`, `apiPost`, `apiPatch`, `apiPut`, `apiDelete`, `apiPostForm`). Các helper tự động loại bỏ query params rỗng (`null`, `undefined`, `""`).
- Mọi thao tác upload trực tiếp S3 Presigned PUT (Video `.mp4`, Avatar, Thumbnail) dùng chung 1 hàm `uploadToPresignedUrl(url, file, onProgress, signal)` (không gửi kèm `Authorization` header của ứng dụng).
- Dùng chung `PaginatedResponse<T>` và `PaginationParams` cho toàn bộ API phân trang.
- Mỗi feature khai báo Query Key Factory riêng (`<domain>Keys`) và invalidate đúng key sau khi `useMutation` thành công.
- Khi cần phát luồng video HLS (bao gồm cả video `PENDING_REVIEW` / `PRIVATE` cho `MODERATOR`, `ADMIN`, `SUPER_ADMIN`), luôn gọi `GET /api/v1/videos/{video_id}/playback` kèm Bearer token và phát qua `HlsVideoPlayer`.
