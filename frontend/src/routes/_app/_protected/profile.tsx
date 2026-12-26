import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Camera, KeyRound, Pencil, Plus } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { z } from 'zod'
import { getErrorMessage } from '@/lib/api-error'
import {
  APPEAL_STATUS_META,
  REPORT_STATUS_META,
  ROLE_META,
  VIDEO_STATUS_META,
  VideoStatus,
  VIOLATION_TYPE_LABEL,
} from '@/lib/enum-labels'
import { formatDateTime } from '@/lib/format'
import {
  avatarFileSchema,
  DISPLAY_NAME_MAX_LENGTH,
  pageParamSchema,
  USERNAME_MAX_LENGTH,
} from '@/lib/schemas'
import { useZodForm } from '@/lib/use-zod-form'
import { authApi } from '@/features/auth/api'
import { useAuth } from '@/features/auth/AuthContext'
import { changePasswordSchema } from '@/features/auth/schemas'
import { PasswordChecklist } from '@/features/auth/components/AuthCard'
import { usersApi } from '@/features/users/api'
import { userKeys } from '@/features/users/hooks'
import { FollowListModal } from '@/features/users/components/FollowListModal'
import { updateProfileSchema } from '@/features/users/schemas'
import { Avatar, VideoThumbnailCard } from '@/components/shared'
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  DataTable,
  EmptyState,
  FormField,
  Input,
  Modal,
  Pagination,
  Select,
  StatusBadge,
  Tabs,
  Textarea,
  useToast,
  type ColumnDef,
} from '@/components/ui'
import type { VideoAppealResponse, VideoReportResponse } from '@/features/videos/types'

const ProfileTab = {
  VIDEOS: 'videos',
  LIKED: 'liked',
  BOOKMARKS: 'bookmarks',
  REPORTS: 'reports',
  APPEALS: 'appeals',
} as const
type ProfileTab = (typeof ProfileTab)[keyof typeof ProfileTab]

const searchSchema = z.object({
  tab: z.enum(['videos', 'liked', 'bookmarks', 'reports', 'appeals']).optional(),
  page: pageParamSchema.optional(),
})

export const Route = createFileRoute('/_app/_protected/profile')({
  validateSearch: (search) => searchSchema.parse(search),
  component: ProfilePage,
})

function ProfilePage() {
  const { user, setUser } = useAuth()
  const { tab = ProfileTab.VIDEOS, page = 1 } = Route.useSearch()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const avatarInputRef = useRef<HTMLInputElement>(null)

  const [statusFilter, setStatusFilter] = useState<VideoStatus | ''>('')
  const [editOpen, setEditOpen] = useState(false)
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [followersOpen, setFollowersOpen] = useState(false)
  const [avatarBusy, setAvatarBusy] = useState(false)
  const [savingProfile, setSavingProfile] = useState(false)
  const [savingPassword, setSavingPassword] = useState(false)

  const profileForm = useZodForm(updateProfileSchema, {
    username: user?.username ?? '',
    display_name: user?.display_name ?? '',
    bio: user?.bio ?? '',
  })

  const passwordForm = useZodForm(changePasswordSchema, {
    old_password: '',
    new_password: '',
    confirm_password: '',
  })

  const myVideosQuery = useQuery({
    queryKey: userKeys.videos(user?.id ?? '', { page, status: statusFilter || undefined }),
    queryFn: () =>
      usersApi.getUserVideos(user!.id, {
        page,
        page_size: 12,
        status: statusFilter || undefined,
      }),
    enabled: Boolean(user?.id) && tab === ProfileTab.VIDEOS,
  })

  const likedQuery = useQuery({
    queryKey: userKeys.liked(page),
    queryFn: () => usersApi.getLikedVideos({ page, page_size: 12 }),
    enabled: tab === ProfileTab.LIKED,
  })

  const bookmarksQuery = useQuery({
    queryKey: userKeys.bookmarks(page),
    queryFn: () => usersApi.getBookmarks({ page, page_size: 12 }),
    enabled: tab === ProfileTab.BOOKMARKS,
  })

  const reportsQuery = useQuery({
    queryKey: userKeys.reports(page),
    queryFn: () => usersApi.getMyReports({ page, page_size: 20 }),
    enabled: tab === ProfileTab.REPORTS,
  })

  const appealsQuery = useQuery({
    queryKey: userKeys.appeals(page),
    queryFn: () => usersApi.getMyAppeals({ page, page_size: 20 }),
    enabled: tab === ProfileTab.APPEALS,
  })

  const followersQuery = useQuery({
    queryKey: userKeys.followers(user?.id ?? '', { page: 1, page_size: 1 }),
    queryFn: () => usersApi.getFollowers(user!.id, { page: 1, page_size: 1 }),
    enabled: Boolean(user?.id),
  })

  const followingsQuery = useQuery({
    queryKey: userKeys.followings(user?.id ?? '', { page: 1, page_size: 1 }),
    queryFn: () => usersApi.getFollowings(user!.id, { page: 1, page_size: 1 }),
    enabled: Boolean(user?.id),
  })

  if (!user) return null

  function openEditModal(): void {
    profileForm.reset({
      username: user!.username,
      display_name: user!.display_name,
      bio: user!.bio ?? '',
    })
    setEditOpen(true)
  }

  async function handleSaveProfile(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = profileForm.validate()
    if (!data) return
    setSavingProfile(true)
    try {
      const updated = await usersApi.updateMe({
        username: data.username,
        display_name: data.display_name,
        bio: data.bio.trim() || null,
      })
      setUser(updated)
      void queryClient.invalidateQueries({ queryKey: userKeys.detail(user!.id) })
      toast.success('Đã cập nhật hồ sơ.')
      setEditOpen(false)
    } catch (error) {
      profileForm.applyApiError(error, 'Không thể cập nhật hồ sơ.')
    } finally {
      setSavingProfile(false)
    }
  }

  async function handleAvatarUpload(file: File | undefined): Promise<void> {
    if (!file) return
    const parsed = avatarFileSchema.safeParse(file)
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? 'Ảnh đại diện không hợp lệ.')
      return
    }
    setAvatarBusy(true)
    try {
      const updated = await usersApi.uploadAvatar(parsed.data)
      setUser(updated)
      toast.success('Đã tải ảnh đại diện lên. Ảnh của bạn sẽ được áp dụng sau khi hoàn tất kiểm duyệt.')
    } catch (error) {
      toast.error(getErrorMessage(error, 'Không thể tải ảnh đại diện.'))
    } finally {
      setAvatarBusy(false)
      if (avatarInputRef.current) avatarInputRef.current.value = ''
    }
  }

  async function handleChangePassword(event: FormEvent): Promise<void> {
    event.preventDefault()
    const data = passwordForm.validate()
    if (!data) return
    setSavingPassword(true)
    try {
      await authApi.changePassword({
        old_password: data.old_password,
        new_password: data.new_password,
      })
      toast.success('Đổi mật khẩu thành công. Vui lòng đăng nhập lại.')
      setPasswordOpen(false)
      passwordForm.reset()
      void navigate({ to: '/login' })
    } catch (error) {
      passwordForm.applyApiError(error, 'Không thể đổi mật khẩu.')
    } finally {
      setSavingPassword(false)
    }
  }

  const reportColumns: ColumnDef<VideoReportResponse>[] = [
    {
      key: 'video',
      header: 'Video',
      render: (row) => (
        <Link
          to="/"
          search={{ view: 'video', videoId: row.video_id }}
          className="text-xs font-medium text-brand-hover hover:underline"
        >
          {row.video_id.slice(0, 8)}…
        </Link>
      ),
    },
    {
      key: 'type',
      header: 'Loại vi phạm',
      render: (row) => <span className="text-xs">{VIOLATION_TYPE_LABEL[row.violation_type]}</span>,
    },
    {
      key: 'detail',
      header: 'Chi tiết',
      render: (row) => <span className="text-xs text-secondary">{row.detail || '—'}</span>,
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (row) => <StatusBadge meta={REPORT_STATUS_META[row.status]} />,
    },
    {
      key: 'created_at',
      header: 'Ngày gửi',
      render: (row) => <span className="text-xs text-muted tabular-nums">{formatDateTime(row.created_at)}</span>,
    },
  ]

  const appealColumns: ColumnDef<VideoAppealResponse>[] = [
    {
      key: 'video',
      header: 'Video',
      render: (row) => (
        <Link
          to="/videos/$videoId/edit"
          params={{ videoId: row.video_id }}
          className="text-xs font-medium text-brand-hover hover:underline"
        >
          {row.video_id.slice(0, 8)}…
        </Link>
      ),
    },
    {
      key: 'detail',
      header: 'Nội dung khiếu nại',
      render: (row) => <span className="text-xs text-primary">{row.detail}</span>,
    },
    {
      key: 'status',
      header: 'Trạng thái',
      render: (row) => <StatusBadge meta={APPEAL_STATUS_META[row.status]} />,
    },
    {
      key: 'created_at',
      header: 'Ngày gửi',
      render: (row) => <span className="text-xs text-muted tabular-nums">{formatDateTime(row.created_at)}</span>,
    },
  ]

  const activeVideoQuery =
    tab === ProfileTab.VIDEOS ? myVideosQuery : tab === ProfileTab.LIKED ? likedQuery : bookmarksQuery

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 lg:px-6">
      <div className="flex flex-col gap-5 rounded-2xl border border-border-subtle bg-surface-1 p-6 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <div className="relative">
            <Avatar src={user.avatar_url} name={user.display_name} size="xl" />
            <input
              ref={avatarInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hidden
              onChange={(event) => void handleAvatarUpload(event.target.files?.[0])}
            />
            <button
              type="button"
              disabled={avatarBusy}
              onClick={() => avatarInputRef.current?.click()}
              aria-label="Đổi ảnh đại diện"
              className="absolute right-0 bottom-0 grid size-7 place-items-center rounded-full border border-border-subtle bg-surface-2 text-primary shadow hover:bg-brand hover:text-white"
            >
              <Camera className="size-3.5" />
            </button>
          </div>

          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold tracking-tight text-primary">{user.display_name}</h1>
              <Badge tone={ROLE_META[user.role].tone}>{ROLE_META[user.role].label}</Badge>
            </div>
            <p className="text-sm text-secondary">@{user.username} · {user.email}</p>
            {user.bio && <p className="max-w-xl pt-1 text-sm text-primary/90">{user.bio}</p>}
            <div className="flex items-center gap-4 pt-1.5 text-xs text-secondary">
              <button
                type="button"
                onClick={() => setFollowersOpen(true)}
                className="transition-colors hover:text-primary"
              >
                <strong className="tabular-nums text-primary">{followersQuery.data?.total ?? 0}</strong> người theo dõi
              </button>
              <Link to="/following" className="transition-colors hover:text-primary">
                <strong className="tabular-nums text-primary">{followingsQuery.data?.total ?? 0}</strong> đang theo dõi
              </Link>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" leftIcon={<Pencil className="size-3.5" />} onClick={openEditModal}>
            Sửa hồ sơ
          </Button>
          <Button
            variant="ghost"
            size="sm"
            leftIcon={<KeyRound className="size-3.5" />}
            onClick={() => {
              passwordForm.reset()
              setPasswordOpen(true)
            }}
          >
            Đổi mật khẩu
          </Button>
          <Link to="/upload">
            <Button size="sm" leftIcon={<Plus className="size-3.5" />}>
              Tải video
            </Button>
          </Link>
        </div>
      </div>

      <Tabs
        variant="underline"
        value={tab}
        onChange={(nextTab) => void navigate({ to: '/profile', search: { tab: nextTab, page: 1 } })}
        items={[
          { id: ProfileTab.VIDEOS, label: 'Video của tôi' },
          { id: ProfileTab.LIKED, label: 'Đã thích' },
          { id: ProfileTab.BOOKMARKS, label: 'Đã lưu' },
          { id: ProfileTab.REPORTS, label: 'Báo cáo đã gửi' },
          { id: ProfileTab.APPEALS, label: 'Khiếu nại của tôi' },
        ]}
      />

      {tab === ProfileTab.VIDEOS || tab === ProfileTab.LIKED || tab === ProfileTab.BOOKMARKS ? (
        <div className="space-y-4">
          {tab === ProfileTab.VIDEOS && (
            <div className="flex items-center justify-end">
              <Select
                className="w-48"
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value as VideoStatus | '')
                  void navigate({ to: '/profile', search: { tab: ProfileTab.VIDEOS, page: 1 } })
                }}
              >
                <option value="">Tất cả trạng thái</option>
                {Object.entries(VIDEO_STATUS_META).map(([key, meta]) => (
                  <option key={key} value={key}>
                    {meta.label}
                  </option>
                ))}
              </Select>
            </div>
          )}

          {(activeVideoQuery.data?.items ?? []).length === 0 && !activeVideoQuery.isLoading ? (
            <EmptyState
              title="Chưa có video nào trong mục này"
              action={
                tab === ProfileTab.VIDEOS ? (
                  <Link to="/upload">
                    <Button>Tải video đầu tiên</Button>
                  </Link>
                ) : undefined
              }
            />
          ) : (
            <>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
                {(activeVideoQuery.data?.items ?? []).map((video) => (
                  <VideoThumbnailCard
                    key={video.id}
                    video={video}
                    showStatus={tab === ProfileTab.VIDEOS}
                    onClick={() =>
                      void navigate(
                        tab === ProfileTab.VIDEOS
                          ? { to: '/videos/$videoId/edit', params: { videoId: video.id } }
                          : tab === ProfileTab.BOOKMARKS
                            ? {
                                to: '/',
                                search: {
                                  source: 'bookmarks',
                                  view: 'video',
                                  videoId: video.id,
                                  page,
                                },
                              }
                            : {
                                to: '/',
                                search: {
                                  source: 'liked',
                                  view: 'video',
                                  videoId: video.id,
                                  page,
                                },
                              },
                      )
                    }
                  />
                ))}
              </div>
              <Pagination
                page={activeVideoQuery.data?.page ?? 1}
                totalPages={activeVideoQuery.data?.total_pages ?? 1}
                total={activeVideoQuery.data?.total}
                onPageChange={(nextPage) =>
                  void navigate({ to: '/profile', search: { tab, page: nextPage } })
                }
                className="rounded-xl border border-border-subtle bg-surface-1"
              />
            </>
          )}
        </div>
      ) : tab === ProfileTab.REPORTS ? (
        <Card>
          <DataTable
            columns={reportColumns}
            data={reportsQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={reportsQuery.isLoading}
            emptyTitle="Bạn chưa gửi báo cáo nào"
          />
          <Pagination
            page={reportsQuery.data?.page ?? 1}
            totalPages={reportsQuery.data?.total_pages ?? 1}
            total={reportsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/profile', search: { tab: ProfileTab.REPORTS, page: nextPage } })
            }
          />
        </Card>
      ) : (
        <Card>
          <DataTable
            columns={appealColumns}
            data={appealsQuery.data?.items ?? []}
            getRowKey={(row) => row.id}
            isLoading={appealsQuery.isLoading}
            emptyTitle="Bạn chưa có khiếu nại nào"
          />
          <Pagination
            page={appealsQuery.data?.page ?? 1}
            totalPages={appealsQuery.data?.total_pages ?? 1}
            total={appealsQuery.data?.total}
            onPageChange={(nextPage) =>
              void navigate({ to: '/profile', search: { tab: ProfileTab.APPEALS, page: nextPage } })
            }
          />
        </Card>
      )}

      <FollowListModal
        open={followersOpen}
        userId={user.id}
        mode="followers"
        onClose={() => setFollowersOpen(false)}
      />

      <Modal open={editOpen} title="Chỉnh sửa hồ sơ" onClose={() => setEditOpen(false)}>
        <form onSubmit={handleSaveProfile} className="space-y-4" noValidate>
          <FormField
            label="Tên người dùng (username)"
            error={profileForm.errors.username}
            counter={{ current: profileForm.values.username.length, max: USERNAME_MAX_LENGTH }}
          >
            <Input
              maxLength={USERNAME_MAX_LENGTH}
              value={profileForm.values.username}
              hasError={Boolean(profileForm.errors.username)}
              onChange={(event) => profileForm.setField('username', event.target.value)}
            />
          </FormField>

          <FormField
            label="Tên hiển thị"
            error={profileForm.errors.display_name}
            counter={{ current: profileForm.values.display_name.length, max: DISPLAY_NAME_MAX_LENGTH }}
          >
            <Input
              maxLength={DISPLAY_NAME_MAX_LENGTH}
              value={profileForm.values.display_name}
              hasError={Boolean(profileForm.errors.display_name)}
              onChange={(event) => profileForm.setField('display_name', event.target.value)}
            />
          </FormField>

          <FormField
            label="Giới thiệu"
            optional
            error={profileForm.errors.bio}
            counter={{ current: profileForm.values.bio.length, max: 500 }}
          >
            <Textarea
              rows={3}
              maxLength={500}
              value={profileForm.values.bio}
              onChange={(event) => profileForm.setField('bio', event.target.value)}
            />
          </FormField>

          <AlertBanner>{profileForm.formError}</AlertBanner>

          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setEditOpen(false)}>
              Hủy
            </Button>
            <Button type="submit" isLoading={savingProfile}>
              Lưu hồ sơ
            </Button>
          </div>
        </form>
      </Modal>

      <Modal open={passwordOpen} title="Đổi mật khẩu" onClose={() => setPasswordOpen(false)}>
        <form onSubmit={handleChangePassword} className="space-y-4" noValidate>
          <FormField label="Mật khẩu hiện tại" error={passwordForm.errors.old_password}>
            <Input
              type="password"
              value={passwordForm.values.old_password}
              hasError={Boolean(passwordForm.errors.old_password)}
              onChange={(event) => passwordForm.setField('old_password', event.target.value)}
            />
          </FormField>
          <FormField label="Mật khẩu mới" error={passwordForm.errors.new_password}>
            <Input
              type="password"
              value={passwordForm.values.new_password}
              hasError={Boolean(passwordForm.errors.new_password)}
              onChange={(event) => passwordForm.setField('new_password', event.target.value)}
            />
          </FormField>
          <PasswordChecklist value={passwordForm.values.new_password} />
          <FormField label="Xác nhận mật khẩu mới" error={passwordForm.errors.confirm_password}>
            <Input
              type="password"
              value={passwordForm.values.confirm_password}
              hasError={Boolean(passwordForm.errors.confirm_password)}
              onChange={(event) => passwordForm.setField('confirm_password', event.target.value)}
            />
          </FormField>
          <AlertBanner>{passwordForm.formError}</AlertBanner>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setPasswordOpen(false)}>
              Hủy
            </Button>
            <Button type="submit" isLoading={savingPassword}>
              Cập nhật mật khẩu
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
