import { expect, test, type Page } from '@playwright/test'

const userId = 'e2e-user'
const videoId = 'e2e-video'
const moderatorId = 'e2e-moderator'
const ownerId = 'video-owner'

const emptyPage = {
  items: [],
  total: 0,
  page: 1,
  page_size: 20,
  total_pages: 0,
}

function makeUser(role: string) {
  return {
    id: role === 'MODERATOR' ? moderatorId : userId,
    email: 'janus@example.test',
    username: role === 'MODERATOR' ? 'moderator' : 'janususer',
    display_name: role === 'MODERATOR' ? 'E2E Moderator' : 'Janus User',
    bio: null,
    avatar_url: null,
    role,
    is_active: true,
    is_email_verified: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

function makeVideo(overrides: Record<string, unknown> = {}) {
  return {
    id: videoId,
    owner_id: ownerId,
    thumbnail_url: null,
    hls_master_path: null,
    mime_type: 'video/mp4',
    size_bytes: 1024,
    video_duration_ms: 20_000,
    width: 720,
    height: 1280,
    caption: 'Video kiểm thử E2E',
    description: 'Video dùng cho kiểm thử giao diện.',
    visibility: 'PUBLIC',
    allow_comments: true,
    status: 'PUBLISHED',
    view_count: 10,
    like_count: 2,
    comment_count: 0,
    published_at: '2026-01-01T00:00:00Z',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides,
  }
}

function makeQueueVideo(claimed: boolean) {
  const moderator = makeUser('MODERATOR')
  return {
    ...makeVideo({
      id: 'moderation-video',
      owner_id: ownerId,
      caption: 'Video chờ hậu kiểm',
      status: 'PENDING_REVIEW',
      published_at: null,
    }),
    owner: {
      id: ownerId,
      username: 'video-owner',
      display_name: 'Video Owner',
      avatar_url: null,
    },
    claimed_by: claimed
      ? {
          id: moderator.id,
          username: moderator.username,
          display_name: moderator.display_name,
          avatar_url: null,
        }
      : null,
    claimed_at: claimed ? '2026-01-02T00:00:00Z' : null,
  }
}

function makeReportGroup() {
  const video = makeQueueVideo(false)
  video.status = 'PUBLISHED'
  video.caption = 'Video bị báo cáo'
  const report = {
    id: 'video-report-1',
    video_id: video.id,
    reporter_id: userId,
    reporter: { id: userId, username: 'janususer', display_name: 'Janus User', avatar_url: null },
    violation_type: 'VIOLENCE_OR_GRAPHIC',
    detail: 'Có cảnh bạo lực.',
    status: 'OPEN',
    created_at: '2026-01-02T00:00:00Z',
  }
  return {
    video,
    report_count: 1,
    latest_reported_at: report.created_at,
    reports: [report],
  }
}

function makeAppeal() {
  return {
    id: 'appeal-1',
    video_id: 'appealed-video',
    appellant_id: 'appealing-user',
    appellant: {
      id: 'appealing-user',
      username: 'appealinguser',
      display_name: 'Appealing User',
      avatar_url: null,
    },
    moderator_id: null,
    moderator: null,
    detail: 'Tôi cho rằng video bị từ chối nhầm.',
    status: 'OPEN',
    decision_reason: null,
    created_at: '2026-01-02T00:00:00Z',
    decided_at: null,
    video: {
      id: 'appealed-video',
      owner_id: ownerId,
      owner: {
        id: ownerId,
        username: 'video-owner',
        display_name: 'Video Owner',
        avatar_url: null,
      },
      caption: 'Video có khiếu nại',
      status: 'REJECTED',
      visibility: 'PUBLIC',
      thumbnail_url: null,
    },
  }
}

interface WorkflowOptions {
  role?: string
  includeFeedVideo?: boolean
  initiallyClaimed?: boolean
  includeReport?: boolean
  includeAppeal?: boolean
}

async function prepareAuthenticatedPage(
  page: Page,
  options: WorkflowOptions = {},
): Promise<Array<{ method: string; path: string; body: unknown }>> {
  const role = options.role ?? 'USER'
  const currentUser = makeUser(role)
  await page.addInitScript(() => {
    localStorage.setItem('janus.access_token', 'e2e-access')
    localStorage.setItem('janus.refresh_token', 'e2e-refresh')
  })

  const requests: Array<{ method: string; path: string; body: unknown }> = []
  let comments: Array<Record<string, unknown>> = []
  let claimed = options.initiallyClaimed ?? false
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const method = request.method()
    const path = url.pathname.replace('/api/v1', '')
    const rawBody = request.postData()
    const body = rawBody ? JSON.parse(rawBody) : null
    requests.push({ method, path, body })

    if (method === 'GET' && path === '/users/me') {
      await route.fulfill({ json: currentUser })
      return
    }

    if (method === 'GET' && path === '/videos/feed') {
      await route.fulfill({
        json: {
          items: options.includeFeedVideo
            ? [
                {
                  ...makeVideo(),
                  owner: {
                    id: ownerId,
                    username: 'video-owner',
                    display_name: 'Video Owner',
                    avatar_url: null,
                  },
                  labels: [],
                  playback_url: '',
                  playback_expires_in: 0,
                },
              ]
            : [],
        },
      })
      return
    }

    if (method === 'GET' && path.startsWith('/users/me/')) {
      await route.fulfill({ json: emptyPage })
      return
    }

    if (method === 'GET' && path.endsWith('/followings')) {
      await route.fulfill({ json: emptyPage })
      return
    }

    if (method === 'GET' && path === '/labels/') {
      await route.fulfill({ json: emptyPage })
      return
    }

    if (method === 'GET' && path === '/notifications/unread-status') {
      await route.fulfill({ json: { unread_count: 0 } })
      return
    }

    if (method === 'GET' && path === `/videos/${videoId}/comments`) {
      await route.fulfill({
        json: { ...emptyPage, items: comments, total: comments.length },
      })
      return
    }

    if (method === 'POST' && path === `/videos/${videoId}/comments`) {
      const comment = {
        id: 'comment-1',
        video_id: videoId,
        author_id: currentUser.id,
        parent_id: null,
        content: (body as { content: string }).content,
        like_count: 0,
        reply_count: 0,
        created_at: '2026-01-02T00:00:00Z',
        updated_at: '2026-01-02T00:00:00Z',
      }
      comments = [comment]
      await route.fulfill({ json: comment })
      return
    }

    if (method === 'GET' && path === '/mod/videos') {
      await route.fulfill({
        json: { ...emptyPage, items: [makeQueueVideo(claimed)], total: 1, total_pages: 1 },
      })
      return
    }

    if (method === 'POST' && path === '/mod/videos/moderation-video/claim') {
      claimed = true
      await route.fulfill({ json: makeQueueVideo(true) })
      return
    }

    if (method === 'POST' && path === '/mod/videos/moderation-video/release') {
      claimed = false
      await route.fulfill({ json: makeQueueVideo(false) })
      return
    }

    if (method === 'GET' && path === '/mod/videos/moderation-video/moderation-reviews') {
      await route.fulfill({ json: emptyPage })
      return
    }

    if (method === 'GET' && path === '/mod/videos/moderation-video/ai-moderations') {
      await route.fulfill({ json: [] })
      return
    }

    if (method === 'GET' && path === `/videos/${videoId}/playback`) {
      await route.fulfill({ json: { playback_url: '', expires_in: 0 } })
      return
    }

    if (method === 'GET' && path === '/mod/reports/videos') {
      const items = options.includeReport ? [makeReportGroup()] : []
      await route.fulfill({ json: { ...emptyPage, items, total: items.length, total_pages: 1 } })
      return
    }

    if (method === 'PATCH' && path === '/mod/reports/videos/moderation-video') {
      await route.fulfill({
        json: {
          video_id: 'moderation-video',
          status: (body as { status: string }).status,
          updated_count: 1,
          video_status: 'REJECTED',
        },
      })
      return
    }

    if (method === 'GET' && path === '/mod/appeals') {
      const items = options.includeAppeal ? [makeAppeal()] : []
      await route.fulfill({ json: { ...emptyPage, items, total: items.length, total_pages: 1 } })
      return
    }

    if (method === 'PATCH' && path === '/mod/appeals/appeal-1') {
      await route.fulfill({
        json: { ...makeAppeal(), status: (body as { status: string }).status },
      })
      return
    }

    if (method === 'GET' && path.startsWith('/videos/')) {
      await route.fulfill({ json: makeVideo() })
      return
    }

    await route.fulfill({ json: { message: 'ok' } })
  })

  return requests
}

test('authenticated user can like and save a feed video', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, { includeFeedVideo: true })
  await page.goto('/')

  const likeButton = page.getByRole('button', { name: 'Thích video' })
  await expect(likeButton).toContainText('2')
  await likeButton.click()
  await expect(likeButton).toContainText('3')
  await expect.poll(() =>
    requests.some((request) => request.method === 'PUT' && request.path === `/videos/${videoId}/like`),
  ).toBe(true)

  await page.getByRole('button', { name: 'Lưu video' }).click()
  await expect(page.getByRole('button', { name: 'Bỏ lưu video' })).toBeVisible()
  await expect.poll(() =>
    requests.some((request) => request.method === 'PUT' && request.path === `/videos/${videoId}/bookmark`),
  ).toBe(true)
})

test('authenticated user can post a comment', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, { includeFeedVideo: true })
  await page.goto('/')
  await page.getByRole('button', { name: 'Mở bình luận' }).click()

  const commentInput = page.getByPlaceholder('Viết bình luận của bạn…')
  await commentInput.fill('Bình luận E2E')
  await page.getByRole('button', { name: 'Gửi bình luận' }).click()

  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'POST' &&
        request.path === `/videos/${videoId}/comments` &&
        (request.body as { content: string }).content === 'Bình luận E2E',
    ),
  ).toBe(true)
  await expect(page.getByText('Đã đăng bình luận.')).toBeVisible()
})

test('authenticated user can submit a video report', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, { includeFeedVideo: true })
  await page.goto('/')
  await page.getByRole('button', { name: 'Báo cáo video' }).click()
  await page.getByLabel('Loại vi phạm').selectOption('VIOLENCE_OR_GRAPHIC')
  await page.getByLabel('Chi tiết bổ sung').fill('Nội dung có cảnh bạo lực.')
  await page.getByRole('button', { name: 'Gửi báo cáo' }).click()

  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'POST' &&
        request.path === `/videos/${videoId}/reports` &&
        (request.body as { violation_type: string; detail: string }).violation_type ===
          'VIOLENCE_OR_GRAPHIC',
    ),
  ).toBe(true)
  await expect(page.getByText('Đã gửi báo cáo vi phạm.')).toBeVisible()
})

test('upload rejects an unsupported file and invalid metadata without creating a video', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page)
  await page.goto('/upload')

  const fileInput = page.locator('input[type="file"]')
  await fileInput.setInputFiles({
    name: 'not-a-video.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('not a video'),
  })
  await expect(page.getByText('Chỉ hỗ trợ định dạng video MP4.', { exact: true })).toBeVisible()

  await fileInput.setInputFiles({
    name: 'valid-video.mp4',
    mimeType: 'video/mp4',
    buffer: Buffer.from('e2e-test-video'),
  })
  await page.getByLabel('Mô tả chi tiết').fill('x'.repeat(2001))
  await page.getByRole('button', { name: 'Tải lên và xử lý' }).click()

  await expect(page.getByText('Mô tả tối đa 2000 ký tự.')).toBeVisible()
  expect(requests.some((request) => request.method === 'POST' && request.path === '/videos/')).toBe(false)
})

test('moderator can claim and release a video in the queue', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, { role: 'MODERATOR' })
  await page.goto('/moderation')

  await page.getByRole('button', { name: 'Nhận duyệt' }).click()
  await expect.poll(() =>
    requests.some((request) => request.method === 'POST' && request.path.endsWith('/claim')),
  ).toBe(true)
  await expect(page.getByRole('button', { name: 'Nhả' })).toBeVisible()

  await page.getByRole('button', { name: 'Nhả' }).click()
  await expect.poll(() =>
    requests.some((request) => request.method === 'POST' && request.path.endsWith('/release')),
  ).toBe(true)
  await expect(page.getByText('Chưa nhận', { exact: true })).toBeVisible()
})

test('moderator can approve a claimed video', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, {
    role: 'MODERATOR',
    initiallyClaimed: true,
  })
  await page.goto('/moderation')
  await page.getByRole('button', { name: 'Xem', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Duyệt' }).click()

  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'POST' &&
        request.path === '/mod/videos/moderation-video/moderation-reviews' &&
        (request.body as { status: string }).status === 'APPROVE',
    ),
  ).toBe(true)
  await expect(page.getByText('Đã lưu quyết định kiểm duyệt.')).toBeVisible()
})

test('moderator must provide a reason before rejecting a claimed video', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, {
    role: 'MODERATOR',
    initiallyClaimed: true,
  })
  await page.goto('/moderation')
  await page.getByRole('button', { name: 'Xem', exact: true }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Từ chối' }).click()

  const rejectDialog = page.getByRole('dialog', { name: 'Từ chối video' })
  await rejectDialog.getByRole('button', { name: 'Xác nhận từ chối' }).click()
  await expect(rejectDialog.getByRole('alert')).toHaveText('Lý do từ chối không được để trống.')
  expect(
    requests.some((request) => request.method === 'POST' && request.path.endsWith('/moderation-reviews')),
  ).toBe(false)

  await rejectDialog.getByPlaceholder('Ghi rõ lý do để tác giả biết và có thể khiếu nại nếu cần...').fill('Vi phạm tiêu chuẩn cộng đồng.')
  await rejectDialog.getByRole('button', { name: 'Xác nhận từ chối' }).click()
  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'POST' &&
        request.path === '/mod/videos/moderation-video/moderation-reviews' &&
        (request.body as { status: string; reject_reason: string }).status === 'REJECT' &&
        (request.body as { reject_reason: string }).reject_reason === 'Vi phạm tiêu chuẩn cộng đồng.',
    ),
  ).toBe(true)
})

test('moderator can resolve open reports for a video', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, {
    role: 'MODERATOR',
    includeReport: true,
  })
  await page.goto('/moderation?tab=reports')
  await page.getByRole('button', { name: 'Xác nhận xử lý tất cả' }).click()

  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'PATCH' &&
        request.path === '/mod/reports/videos/moderation-video' &&
        (request.body as { status: string }).status === 'RESOLVED',
    ),
  ).toBe(true)
  await expect(page.getByText('Đã xử lý 1 báo cáo và gỡ video.')).toBeVisible()
})

test('moderator can decide an appeal and submit a decision reason', async ({ page }) => {
  const requests = await prepareAuthenticatedPage(page, {
    role: 'MODERATOR',
    includeAppeal: true,
  })
  await page.goto('/moderation?tab=appeals')
  await page.getByRole('button', { name: 'Chấp thuận', exact: true }).click()

  const appealDialog = page.getByRole('dialog', { name: 'Chấp thuận khiếu nại' })
  await appealDialog.getByPlaceholder('Ghi chú quyết định xử lý khiếu nại...').fill('Bằng chứng bổ sung phù hợp.')
  await appealDialog.getByRole('button', { name: 'Xác nhận' }).click()

  await expect.poll(() =>
    requests.some(
      (request) =>
        request.method === 'PATCH' &&
        request.path === '/mod/appeals/appeal-1' &&
        (request.body as { status: string; decision_reason: string }).status === 'APPROVED' &&
        (request.body as { decision_reason: string }).decision_reason === 'Bằng chứng bổ sung phù hợp.',
    ),
  ).toBe(true)
  await expect(page.getByText('Đã xử lý khiếu nại.')).toBeVisible()
})
