import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { getErrorMessage } from '@/lib/api-error'
import { USER_ACTION_META } from '@/lib/enum-labels'
import { formatDateTime } from '@/lib/format'
import { useZodForm } from '@/lib/use-zod-form'
import { moderationApi, modKeys } from '../api'
import { suspendSchema, warningSchema } from '../schemas'
import { UserIdentity } from '@/components/shared'
import {
  AlertBanner,
  Button,
  Drawer,
  FormField,
  Pagination,
  Select,
  Spinner,
  StatusBadge,
  Textarea,
  useToast,
} from '@/components/ui'

export function ModUserDrawer({
  userId,
  canWrite,
  onClose,
}: {
  userId: string | null
  canWrite: boolean
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [page, setPage] = useState(1)
  const [mode, setMode] = useState<'none' | 'warn' | 'suspend'>('none')

  const historyQuery = useQuery({
    queryKey: modKeys.userHistory(userId ?? '', page),
    queryFn: () => moderationApi.getUserHistory(userId!, { page, page_size: 10 }),
    enabled: Boolean(userId),
  })

  const warnForm = useZodForm(warningSchema, { reason: '' })
  const suspendForm = useZodForm(suspendSchema, { reason: '', duration_days: 7 })

  const warnMutation = useMutation({
    mutationFn: (reason: string) => moderationApi.warnUser(userId!, { reason }),
    onSuccess: () => {
      toast.success('Đã gửi cảnh cáo và email thông báo.')
      warnForm.reset()
      setMode('none')
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'users', userId] })
    },
    onError: (err) => warnForm.applyApiError(err, getErrorMessage(err)),
  })

  const suspendMutation = useMutation({
    mutationFn: (payload: { reason: string; duration_days: number }) =>
      moderationApi.suspendUser(userId!, payload),
    onSuccess: () => {
      toast.success('Đã tạm đình chỉ quyền đăng video/bình luận.')
      suspendForm.reset()
      setMode('none')
      void queryClient.invalidateQueries({ queryKey: ['moderation', 'users', userId] })
    },
    onError: (err) => suspendForm.applyApiError(err, getErrorMessage(err)),
  })

  function handleWarn(event: FormEvent): void {
    event.preventDefault()
    const data = warnForm.validate()
    if (!data) return
    warnMutation.mutate(data.reason)
  }

  function handleSuspend(event: FormEvent): void {
    event.preventDefault()
    const data = suspendForm.validate()
    if (!data) return
    suspendMutation.mutate(data)
  }

  const target = historyQuery.data?.user

  return (
    <Drawer
      open={Boolean(userId)}
      title="Lịch sử vi phạm người dùng"
      subtitle={target ? `@${target.username} · ${target.email}` : undefined}
      onClose={() => {
        setMode('none')
        onClose()
      }}
    >
      {historyQuery.isLoading ? (
        <div className="flex justify-center py-10">
          <Spinner label="Đang tải lịch sử…" />
        </div>
      ) : historyQuery.isError ? (
        <AlertBanner>{getErrorMessage(historyQuery.error)}</AlertBanner>
      ) : (
        <div className="space-y-5">
          {target && (
            <div className="rounded-xl border border-border-subtle bg-surface-2 p-4">
              <UserIdentity
                displayName={target.display_name}
                username={target.username}
                avatarUrl={target.avatar_url}
                role={target.role}
              />
              {canWrite && (
                <div className="mt-4 flex gap-2">
                  <Button size="sm" variant="amber" onClick={() => setMode(mode === 'warn' ? 'none' : 'warn')}>
                    Gửi cảnh cáo
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => setMode(mode === 'suspend' ? 'none' : 'suspend')}>
                    Tạm đình chỉ
                  </Button>
                </div>
              )}
            </div>
          )}

          {canWrite && mode === 'warn' && (
            <form onSubmit={handleWarn} className="space-y-3 rounded-xl border border-accent/30 bg-accent-soft/20 p-4">
              <FormField label="Lý do cảnh cáo" error={warnForm.errors.reason}>
                <Textarea
                  rows={3}
                  placeholder="Nêu rõ hành vi vi phạm..."
                  value={warnForm.values.reason}
                  onChange={(event) => warnForm.setField('reason', event.target.value)}
                />
              </FormField>
              <AlertBanner>{warnForm.formError}</AlertBanner>
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="ghost" onClick={() => setMode('none')}>
                  Hủy
                </Button>
                <Button size="sm" type="submit" variant="amber" isLoading={warnMutation.isPending}>
                  Xác nhận cảnh cáo
                </Button>
              </div>
            </form>
          )}

          {canWrite && mode === 'suspend' && (
            <form onSubmit={handleSuspend} className="space-y-3 rounded-xl border border-danger/30 bg-danger-soft/20 p-4">
              <FormField label="Thời hạn đình chỉ" error={suspendForm.errors.duration_days}>
                <Select
                  value={String(suspendForm.values.duration_days)}
                  onChange={(event) => suspendForm.setField('duration_days', Number(event.target.value))}
                >
                  <option value="3">3 ngày</option>
                  <option value="7">7 ngày</option>
                  <option value="14">14 ngày</option>
                  <option value="30">30 ngày</option>
                </Select>
              </FormField>
              <FormField label="Lý do đình chỉ" error={suspendForm.errors.reason}>
                <Textarea
                  rows={3}
                  placeholder="Nêu rõ lý do tạm đình chỉ..."
                  value={suspendForm.values.reason}
                  onChange={(event) => suspendForm.setField('reason', event.target.value)}
                />
              </FormField>
              <AlertBanner>{suspendForm.formError}</AlertBanner>
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="ghost" onClick={() => setMode('none')}>
                  Hủy
                </Button>
                <Button size="sm" type="submit" variant="danger" isLoading={suspendMutation.isPending}>
                  Xác nhận đình chỉ
                </Button>
              </div>
            </form>
          )}

          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
              Các quyết định xử lý ({historyQuery.data?.total ?? 0})
            </h3>
            {(historyQuery.data?.items ?? []).length === 0 ? (
              <p className="text-xs text-muted">Người dùng chưa có lịch sử vi phạm.</p>
            ) : (
              <ul className="space-y-2.5">
                {(historyQuery.data?.items ?? []).map((item) => (
                  <li key={item.id} className="rounded-xl border border-border-subtle bg-surface-2/60 p-3.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <StatusBadge meta={USER_ACTION_META[item.action_type]} />
                      <span className="text-muted tabular-nums">{formatDateTime(item.created_at)}</span>
                    </div>
                    <p className="mt-2 text-primary">{item.reason}</p>
                    {item.expires_at && (
                      <p className="mt-1 text-warning">Hết hạn: {formatDateTime(item.expires_at)}</p>
                    )}
                    {item.moderator && (
                      <p className="mt-1 text-muted">Bởi @{item.moderator.username}</p>
                    )}
                  </li>
                ))}
              </ul>
            )}
            <Pagination
              page={historyQuery.data?.page ?? 1}
              totalPages={historyQuery.data?.total_pages ?? 1}
              onPageChange={setPage}
              className="border-t-0 px-0"
            />
          </div>
        </div>
      )}
    </Drawer>
  )
}
