import { Link, useNavigate, useRouterState } from '@tanstack/react-router'
import {
  Bell,
  Bookmark,
  Home,
  LayoutGrid,
  LogIn,
  LogOut,
  Play,
  Rows3,
  Search,
  Settings,
  ShieldCheck,
  Upload,
  User,
  Users,
} from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { isAdminRole, isStaffRole, ROLE_META, UserRole } from '@/lib/enum-labels'
import { useAuth } from '@/features/auth/AuthContext'
import { useNotificationUnreadPolling } from '@/features/notifications/hooks'
import { Badge, Button } from '@/components/ui'
import { UserIdentity } from '@/components/shared'

interface NavLinkItem {
  to: string
  label: string
  icon: typeof Home
  search?: Record<string, string>
  badgeCount?: number
  show: boolean
  isActive: (pathname: string, searchStr: string) => boolean
}

function formatBadgeCount(count: number): string {
  return count > 99 ? '99+' : String(count)
}

function getPageTitle(pathname: string): string {
  if (pathname === '/') return 'Dành cho bạn'
  if (pathname.startsWith('/following')) return 'Đang theo dõi'
  if (pathname.startsWith('/notifications')) return 'Thông báo'
  if (pathname.startsWith('/upload')) return 'Tải video lên'
  if (pathname.startsWith('/profile')) return 'Hồ sơ của tôi'
  if (pathname.startsWith('/moderation')) return 'Kiểm duyệt nội dung'
  if (pathname.startsWith('/admin')) return 'Quản trị hệ thống'
  if (pathname.startsWith('/labels/')) return 'Khám phá theo nhãn'
  if (pathname.startsWith('/users/')) return 'Hồ sơ người dùng'
  if (pathname.endsWith('/edit')) return 'Chỉnh sửa video'
  return 'Janus'
}

export function ReadOnlyRoleBanner({ message }: { message: string }) {
  return (
    <div className="mb-5 flex items-center gap-2.5 rounded-xl border border-info/30 bg-info-soft px-4 py-2.5 text-xs font-medium text-info">
      <ShieldCheck className="size-4 shrink-0" />
      <span>{message}</span>
    </div>
  )
}

export function MainLayout({ children }: { children: ReactNode }) {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const { location } = useRouterState()
  const [searchText, setSearchText] = useState('')
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false)
  const unreadQuery = useNotificationUnreadPolling(isAuthenticated)
  const unreadCount = unreadQuery.data?.unread_count ?? 0

  const pathname = location.pathname
  const searchStr = location.searchStr ?? ''
  const isHome = pathname === '/'
  const searchParams = new URLSearchParams(searchStr)
  const currentQ = searchParams.get('q') || undefined
  const feedView =
    searchParams.get('view') === 'video'
      ? 'video'
      : currentQ || searchParams.get('view') === 'grid'
        ? 'grid'
        : 'video'

  const navItems: NavLinkItem[] = (
    [
      {
        to: '/',
        label: 'Khám phá',
        icon: Home,
        show: true,
        isActive: (p: string) => p === '/',
      },
      {
        to: '/following',
        label: 'Đang theo dõi',
        icon: Users,
        show: isAuthenticated,
        isActive: (p: string) => p.startsWith('/following'),
      },
      {
        to: '/notifications',
        label: 'Thông báo',
        icon: Bell,
        badgeCount: unreadCount,
        show: isAuthenticated,
        isActive: (p: string) => p.startsWith('/notifications'),
      },
      {
        to: '/upload',
        label: 'Tải lên',
        icon: Upload,
        show: isAuthenticated,
        isActive: (p: string) => p.startsWith('/upload'),
      },
      {
        to: '/profile',
        label: 'Hồ sơ',
        icon: User,
        show: isAuthenticated,
        isActive: (p: string, s: string) => p.startsWith('/profile') && !s.includes('tab=bookmarks'),
      },
      {
        to: '/profile',
        label: 'Đã lưu',
        icon: Bookmark,
        search: { tab: 'bookmarks' },
        show: isAuthenticated,
        isActive: (p: string, s: string) => p.startsWith('/profile') && s.includes('tab=bookmarks'),
      },
      {
        to: '/moderation',
        label: 'Kiểm duyệt',
        icon: ShieldCheck,
        show: isStaffRole(user?.role),
        isActive: (p: string) => p.startsWith('/moderation'),
      },
      {
        to: '/admin',
        label: 'Quản trị',
        icon: Settings,
        show: isAdminRole(user?.role),
        isActive: (p: string) => p.startsWith('/admin'),
      },
    ] satisfies NavLinkItem[]
  ).filter((item) => item.show)

  function handleSearch(event: FormEvent): void {
    event.preventDefault()
    const query = searchText.trim()
    setMobileSearchOpen(false)
    void navigate({
      to: '/',
      search: query ? { q: query, view: 'grid' } : { view: 'video' },
    })
  }

  function changeFeedView(next: 'video' | 'grid'): void {
    const qParam = searchParams.get('q') || undefined
    const modeParam = searchParams.get('mode') === 'hybrid' ? 'hybrid' : undefined
    void navigate({
      to: '/',
      search: {
        q: qParam,
        mode: modeParam,
        view: next === 'grid' ? 'grid' : qParam ? 'video' : undefined,
      },
      replace: true,
    })
  }

  async function handleLogout(): Promise<void> {
    // Navigate away from protected routes before clearing auth/query cache to avoid 401 refetch loops.
    await navigate({ to: '/login', replace: true })
    await logout()
  }

  return (
    <div className="min-h-dvh bg-canvas text-primary">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[248px] flex-col gap-5 border-r border-border-subtle bg-subtle px-4 py-5 lg:flex">
        <Link to="/" className="inline-flex items-center gap-2.5 px-2 text-lg font-extrabold tracking-tight text-primary">
          <span className="grid size-8 place-items-center rounded-lg bg-brand text-white shadow-md shadow-brand/30">
            <Play className="ml-0.5 size-4 fill-white" />
          </span>
          <span>Janus</span>
        </Link>

        <form onSubmit={handleSearch} className="relative">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
          <input
            type="search"
            value={searchText}
            onChange={(event) => setSearchText(event.target.value)}
            placeholder="Tìm video, chủ đề, người dùng..."
            aria-label="Tìm kiếm video và người dùng"
            className="h-9 w-full rounded-full border border-border-subtle bg-surface-2 pr-3 pl-9 text-xs text-primary placeholder:text-muted outline-none transition-colors focus:border-brand focus:ring-2 focus:ring-brand/20"
          />
        </form>

        <nav className="flex flex-col gap-1" aria-label="Điều hướng chính">
          {navItems.map((item) => {
            const Icon = item.icon
            const active = item.isActive(pathname, searchStr)
            return (
              <Link
                key={`${item.to}-${item.label}`}
                to={item.to}
                search={item.search}
                className={cn(
                  'flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors',
                  active
                    ? 'bg-brand-soft text-primary ring-1 ring-brand/20'
                    : 'text-secondary hover:bg-surface-2/70 hover:text-primary',
                )}
              >
                <Icon className={cn('size-[18px]', active && 'text-brand')} />
                <span className="flex-1">{item.label}</span>
                {item.badgeCount !== undefined && item.badgeCount > 0 && (
                  <span className="inline-flex min-w-5 items-center justify-center rounded-full bg-brand px-1.5 py-0.5 text-[10px] leading-none font-bold text-white tabular-nums">
                    {formatBadgeCount(item.badgeCount)}
                  </span>
                )}
              </Link>
            )
          })}
        </nav>

        <div className="mt-auto space-y-3 border-t border-border-subtle pt-4">
          {isAuthenticated && user ? (
            <>
              <Link
                to="/profile"
                className="block rounded-xl p-2 transition-colors hover:bg-surface-2"
              >
                <UserIdentity
                  displayName={user.display_name}
                  username={user.username}
                  avatarUrl={user.avatar_url}
                  size="sm"
                />
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-secondary transition-colors hover:bg-danger-soft hover:text-danger"
              >
                <LogOut className="size-4" />
                <span>Đăng xuất</span>
              </button>
            </>
          ) : (
            <div className="space-y-2 rounded-xl border border-border-subtle bg-surface-1 p-3">
              <p className="text-xs leading-relaxed text-secondary">
                Đăng nhập để cá nhân hóa feed, thích, lưu và đăng video của bạn.
              </p>
              <Link to="/login" className="block">
                <Button size="sm" block leftIcon={<LogIn className="size-3.5" />}>
                  Đăng nhập
                </Button>
              </Link>
            </div>
          )}
        </div>
      </aside>

      <div className="flex min-h-dvh flex-col pb-16 lg:pb-0 lg:pl-[248px]">
        <header className="sticky top-0 z-20 flex h-[60px] items-center justify-between gap-4 border-b border-border-subtle bg-subtle/90 px-4 backdrop-blur-md lg:px-6">
          <div className="flex min-w-0 items-center gap-2 text-sm">
            <Link to="/" className="grid size-7 shrink-0 place-items-center rounded-lg bg-brand text-white lg:hidden">
              <Play className="ml-0.5 size-3.5 fill-white" />
            </Link>
            <span className="hidden text-muted sm:inline">Janus</span>
            <span className="hidden text-muted sm:inline">/</span>
            <strong className="truncate font-semibold text-primary">{getPageTitle(pathname)}</strong>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileSearchOpen((prev) => !prev)}
              aria-label="Mở tìm kiếm"
              aria-expanded={mobileSearchOpen}
              className="grid size-8 place-items-center rounded-full border border-border-subtle bg-surface-1 text-secondary transition-colors hover:bg-surface-2 hover:text-primary lg:hidden"
            >
              <Search className="size-4" />
            </button>

            {isAuthenticated && (
              <Link
                to="/notifications"
                aria-label="Thông báo"
                className="relative grid size-8 place-items-center rounded-full border border-border-subtle bg-surface-1 text-secondary transition-colors hover:bg-surface-2 hover:text-primary lg:hidden"
              >
                <Bell className="size-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 inline-flex min-w-4 items-center justify-center rounded-full bg-brand px-1 text-[9px] leading-4 font-bold text-white tabular-nums">
                    {formatBadgeCount(unreadCount)}
                  </span>
                )}
              </Link>
            )}

            {isAuthenticated && user && user.role !== UserRole.USER && (
              <Badge tone={ROLE_META[user.role].tone} dot className="hidden sm:inline-flex">
                {ROLE_META[user.role].label}
              </Badge>
            )}

            {isHome && (
              <div
                className="inline-flex items-center gap-0.5 rounded-full border border-border-subtle bg-surface-1 p-0.5"
                role="group"
                aria-label="Chế độ xem feed"
              >
                <button
                  type="button"
                  onClick={() => changeFeedView('video')}
                  aria-pressed={feedView === 'video'}
                  className={cn(
                    'inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-colors',
                    feedView === 'video' ? 'bg-surface-3 text-primary' : 'text-secondary hover:text-primary',
                  )}
                >
                  <Rows3 className="size-3.5" />
                  <span className="hidden sm:inline">Video dọc</span>
                </button>
                <button
                  type="button"
                  onClick={() => changeFeedView('grid')}
                  aria-pressed={feedView === 'grid'}
                  className={cn(
                    'inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition-colors',
                    feedView === 'grid' ? 'bg-surface-3 text-primary' : 'text-secondary hover:text-primary',
                  )}
                >
                  <LayoutGrid className="size-3.5" />
                  <span className="hidden sm:inline">Lưới</span>
                </button>
              </div>
            )}

            {!isAuthenticated && (
              <Link to="/login">
                <Button variant="ghost" size="sm">
                  Đăng nhập
                </Button>
              </Link>
            )}
          </div>
        </header>

        {mobileSearchOpen && (
          <div className="sticky top-[60px] z-20 border-b border-border-subtle bg-subtle/95 px-4 py-2.5 backdrop-blur-md lg:hidden">
            <form onSubmit={handleSearch} className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
              <input
                type="search"
                value={searchText}
                onChange={(event) => setSearchText(event.target.value)}
                placeholder="Tìm video, chủ đề, người dùng..."
                aria-label="Tìm kiếm video và người dùng"
                autoFocus
                className="h-9 w-full rounded-full border border-border-subtle bg-surface-2 pr-3 pl-9 text-xs text-primary placeholder:text-muted outline-none transition-colors focus:border-brand focus:ring-2 focus:ring-brand/20"
              />
            </form>
          </div>
        )}

        <main className="flex min-h-0 flex-1 flex-col">{children}</main>
      </div>

      <nav
        aria-label="Điều hướng di động"
        className="fixed inset-x-0 bottom-0 z-30 flex h-16 items-center justify-around border-t border-border-subtle bg-subtle/95 px-2 backdrop-blur-md lg:hidden"
      >
        {navItems.slice(0, 5).map((item) => {
          const Icon = item.icon
          const active = item.isActive(pathname, searchStr)
          return (
            <Link
              key={`mob-${item.to}-${item.label}`}
              to={item.to}
              search={item.search}
              className={cn(
                'flex flex-col items-center gap-1 rounded-lg px-2 py-1 text-[10px] font-medium transition-colors',
                active ? 'text-brand' : 'text-secondary',
              )}
            >
              <Icon className="size-5" />
              <span>{item.label}</span>
            </Link>
          )
        })}
      </nav>
    </div>
  )
}
