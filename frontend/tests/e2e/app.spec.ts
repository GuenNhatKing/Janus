import { expect, test, type Page } from '@playwright/test'

const user = {
  id: 'e2e-user',
  email: 'janus@example.test',
  username: 'janususer',
  display_name: 'Janus User',
  bio: null,
  avatar_url: null,
  role: 'USER',
  is_active: true,
  is_email_verified: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const emptyPage = {
  items: [],
  total: 0,
  page: 1,
  page_size: 16,
  total_pages: 0,
}

async function mockApi(page: Page) {
  const requests: string[] = []
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const endpoint = `${request.method()} ${url.pathname.replace('/api/v1', '')}`
    requests.push(`${endpoint}${url.search}`)

    if (endpoint === 'POST /auth/login') {
      await route.fulfill({
        json: { access_token: 'e2e-access', refresh_token: 'e2e-refresh', token_type: 'bearer' },
      })
      return
    }

    if (endpoint === 'GET /users/me') {
      await route.fulfill({ json: user })
      return
    }

    if (endpoint === 'POST /auth/register') {
      await route.fulfill({ json: user })
      return
    }

    if (endpoint === 'POST /auth/logout') {
      await route.fulfill({ json: { message: 'Logged out' } })
      return
    }

    if (endpoint === 'GET /notifications/unread-status') {
      await route.fulfill({ json: { unread_count: 0 } })
      return
    }

    if (endpoint.startsWith('GET /videos/') || endpoint === 'GET /videos/') {
      await route.fulfill({ json: emptyPage })
      return
    }

    if (endpoint === 'GET /labels/') {
      await route.fulfill({ json: emptyPage })
      return
    }

    await route.fulfill({ json: emptyPage })
  })

  return requests
}

test('guest can browse the feed and search for videos', async ({ page }) => {
  const requests = await mockApi(page)
  await page.goto('/')

  await expect(page.getByRole('heading', { name: 'Chưa có video nào để phát' })).toBeVisible()
  const search = page.getByRole('searchbox', { name: 'Tìm kiếm video và người dùng' }).first()
  await search.fill('mèo')
  await search.press('Enter')

  await expect(page).toHaveURL(/q=m%C3%A8o/)
  await expect.poll(() => requests.some((entry) => entry.includes('search=m%C3%A8o'))).toBe(true)
})

test('guest is redirected to login when opening a protected page', async ({ page }) => {
  await mockApi(page)
  await page.goto('/upload')

  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Đăng nhập vào Janus' })).toBeVisible()
})

test('login establishes a session and logout clears it', async ({ page }) => {
  await mockApi(page)
  await page.goto('/login')
  await page.getByLabel('Tên người dùng hoặc Email').fill('janususer')
  await page.getByLabel('Mật khẩu').fill('Password1!')
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()

  await expect(page).toHaveURL('/')
  await expect(page.getByText('janususer').first()).toBeVisible()

  await page.getByRole('button', { name: 'Đăng xuất' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('button', { name: 'Đăng nhập', exact: true })).toBeVisible()
})

test('registration validates input and routes successful registration to OTP', async ({ page }) => {
  await mockApi(page)
  await page.goto('/register')
  await page.getByLabel('Email', { exact: true }).fill('invalid-email')
  await page.getByLabel('Tên người dùng (username)').fill('bad name')
  await page.getByLabel('Tên hiển thị').fill('Nguyen Van A')
  await page.getByLabel('Mật khẩu').fill('weak')
  await page.getByRole('button', { name: 'Tạo tài khoản' }).click()

  await expect(page.getByRole('alert')).toHaveCount(3)

  await page.getByLabel('Email', { exact: true }).fill('janus@example.test')
  await page.getByLabel('Tên người dùng (username)').fill('janususer')
  await page.getByLabel('Mật khẩu').fill('Password1!')
  await page.getByRole('button', { name: 'Tạo tài khoản' }).click()

  await expect(page).toHaveURL(/\/verify-email\?email=janus%40example\.test/)
  await expect(page.getByRole('heading', { name: 'Xác thực Email' })).toBeVisible()
})

test('login form reports required fields without sending an API request', async ({ page }) => {
  const requests = await mockApi(page)
  await page.goto('/login')
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click()

  await expect(page.getByRole('alert')).toHaveCount(2)
  expect(requests.some((entry) => entry.startsWith('POST /auth/login'))).toBe(false)
})
