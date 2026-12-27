import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ChevronDown, Flag, Heart, MessageCircle, Pencil, Send, Trash2, X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { cn } from '@/lib/cn'
import { getErrorMessage } from '@/lib/api-error'
import { isAdminRole } from '@/lib/enum-labels'
import { formatRelativeTime } from '@/lib/format'
import { useAuth } from '@/features/auth/AuthContext'
import { usePublicUser } from '@/features/users/hooks'
import { ReportDialog } from '@/features/videos/components/ReportDialog'
import { Avatar, AuthPromptModal } from '@/components/shared'
import { AlertBanner, Button, ConfirmDialog, Drawer, IconButton, Input, Pagination, Spinner, useToast } from '@/components/ui'
import { commentsApi } from '../api'
import type { VideoCommentResponse } from '../types'

const commentKeys = {
  byVideo: (videoId: string, page: number) => ['comments', videoId, page] as const,
  replies: (commentId: string) => ['comments', 'replies', commentId] as const,
}

function CommentRow({
  comment,
  videoId,
  onReply,
  onAuthRequired,
  isReply = false,
}: {
  comment: VideoCommentResponse
  videoId: string
  onReply?: (comment: VideoCommentResponse) => void
  onAuthRequired: () => void
  isReply?: boolean
}) {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const authorQuery = usePublicUser(comment.author_id)

  const [liked, setLiked] = useState(false)
  const [likeCount, setLikeCount] = useState(comment.like_count)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(comment.content)
  const [showReplies, setShowReplies] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)

  const author = authorQuery.data
  const isAuthor = isAuthenticated && user?.id === comment.author_id
  const canDelete = isAuthor || isAdminRole(user?.role)

  const repliesQuery = useQuery({
    queryKey: commentKeys.replies(comment.id),
    queryFn: () => commentsApi.listReplies(comment.id, { page: 1, page_size: 50 }),
    enabled: !isReply && showReplies,
  })

  const updateMutation = useMutation({
    mutationFn: (content: string) => commentsApi.update(comment.id, content),
    onSuccess: () => {
      setEditing(false)
      void queryClient.invalidateQueries({ queryKey: ['comments', videoId] })
      if (comment.parent_id) {
        void queryClient.invalidateQueries({ queryKey: commentKeys.replies(comment.parent_id) })
      }
      toast.success('Đã cập nhật bình luận.')
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể sửa bình luận.')),
  })

  const deleteMutation = useMutation({
    mutationFn: () => commentsApi.remove(comment.id),
    onSuccess: () => {
      setConfirmDelete(false)
      void queryClient.invalidateQueries({ queryKey: ['comments', videoId] })
      void queryClient.invalidateQueries({ queryKey: ['videos', 'detail', videoId] })
      if (comment.parent_id) {
        void queryClient.invalidateQueries({ queryKey: commentKeys.replies(comment.parent_id) })
      }
      toast.success('Đã xóa bình luận.')
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể xóa bình luận.')),
  })

  async function toggleLike(): Promise<void> {
    if (!isAuthenticated) {
      onAuthRequired()
      return
    }
    const next = !liked
    setLiked(next)
    setLikeCount((prev) => Math.max(0, prev + (next ? 1 : -1)))
    try {
      if (next) await commentsApi.like(comment.id)
      else await commentsApi.unlike(comment.id)
    } catch (err) {
      setLiked(!next)
      setLikeCount((prev) => Math.max(0, prev + (next ? -1 : 1)))
      toast.error(getErrorMessage(err, 'Không thể thích bình luận.'))
    }
  }

  return (
    <div className={cn('space-y-2', isReply && 'ml-10 border-l border-border-subtle pl-3')}>
      <div className="flex gap-2.5">
        <Link to="/users/$userId" params={{ userId: comment.author_id }} className="shrink-0">
          <Avatar src={author?.avatar_url} name={author?.display_name ?? author?.username ?? '?'} size="sm" />
        </Link>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <Link
              to="/users/$userId"
              params={{ userId: comment.author_id }}
              className="text-xs font-semibold text-primary hover:underline"
            >
              {author?.display_name ?? 'Đang tải…'}
            </Link>
            {author && <span className="text-[11px] text-muted">@{author.username}</span>}
            <span className="text-[11px] text-muted">{formatRelativeTime(comment.created_at)}</span>
          </div>

          {editing ? (
            <form
              className="flex items-center gap-2 pt-1"
              onSubmit={(event) => {
                event.preventDefault()
                if (!draft.trim()) return
                updateMutation.mutate(draft.trim())
              }}
            >
              <Input
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="h-8 text-xs"
              />
              <Button size="sm" type="submit" isLoading={updateMutation.isPending}>
                Lưu
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                Hủy
              </Button>
            </form>
          ) : (
            <p className="whitespace-pre-wrap break-words text-sm text-primary/95">{comment.content}</p>
          )}

          <div className="flex flex-wrap items-center gap-3 pt-0.5 text-[11px] text-secondary">
            <button
              type="button"
              onClick={toggleLike}
              className={cn('inline-flex items-center gap-1 hover:text-brand-hover', liked && 'text-brand')}
            >
              <Heart className={cn('size-3.5', liked && 'fill-brand')} />
              <span className="tabular-nums">{likeCount}</span>
            </button>

            {!isReply && onReply && (
              <button
                type="button"
                onClick={() => (isAuthenticated ? onReply(comment) : onAuthRequired())}
                className="inline-flex items-center gap-1 hover:text-primary"
              >
                <MessageCircle className="size-3.5" /> Trả lời
              </button>
            )}

            {isAuthor && !editing && (
              <button
                type="button"
                onClick={() => {
                  setDraft(comment.content)
                  setEditing(true)
                }}
                className="inline-flex items-center gap-1 hover:text-primary"
              >
                <Pencil className="size-3" /> Sửa
              </button>
            )}

            {canDelete && (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="inline-flex items-center gap-1 hover:text-danger"
              >
                <Trash2 className="size-3" /> Xóa
              </button>
            )}

            {isAuthenticated && !isAuthor && (
              <button
                type="button"
                onClick={() => setReportOpen(true)}
                className="inline-flex items-center gap-1 hover:text-warning"
              >
                <Flag className="size-3" /> Báo cáo
              </button>
            )}
          </div>

          {!isReply && comment.reply_count > 0 && (
            <button
              type="button"
              onClick={() => setShowReplies((prev) => !prev)}
              className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-brand-hover hover:underline"
            >
              <ChevronDown className={cn('size-3.5 transition-transform', showReplies && 'rotate-180')} />
              {showReplies ? 'Ẩn phản hồi' : `Xem ${comment.reply_count} phản hồi`}
            </button>
          )}
        </div>
      </div>

      {!isReply && showReplies && (
        <div className="space-y-3 pt-1">
          {repliesQuery.isLoading ? (
            <div className="pl-10">
              <Spinner label="Đang tải phản hồi…" />
            </div>
          ) : (
            (repliesQuery.data?.items ?? []).map((reply) => (
              <CommentRow
                key={reply.id}
                comment={reply}
                videoId={videoId}
                isReply
                onAuthRequired={onAuthRequired}
              />
            ))
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirmDelete}
        title="Xóa bình luận"
        description="Bạn có chắc chắn muốn xóa bình luận này? Các phản hồi bên trong (nếu có) cũng sẽ bị ẩn."
        confirmLabel="Xóa"
        isLoading={deleteMutation.isPending}
        onConfirm={() => deleteMutation.mutate()}
        onClose={() => setConfirmDelete(false)}
      />

      <ReportDialog
        open={reportOpen}
        title="Báo cáo bình luận"
        onClose={() => setReportOpen(false)}
        onSubmit={(payload) => commentsApi.report(comment.id, payload)}
      />
    </div>
  )
}

export function CommentDrawer({
  open,
  videoId,
  allowComments = true,
  commentCount = 0,
  variant = 'drawer',
  onTotalChange,
  onClose,
}: {
  open: boolean
  videoId: string
  allowComments?: boolean
  commentCount?: number
  variant?: 'drawer' | 'panel'
  onTotalChange?: (videoId: string, total: number) => void
  onClose: () => void
}) {
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [page, setPage] = useState(1)
  const [content, setContent] = useState('')
  const [replyTo, setReplyTo] = useState<VideoCommentResponse | null>(null)
  const [authPrompt, setAuthPrompt] = useState(false)

  const commentsQuery = useQuery({
    queryKey: commentKeys.byVideo(videoId, page),
    queryFn: () => commentsApi.listByVideo(videoId, { page, page_size: 20 }),
    enabled: open,
  })

  const totalComments = commentsQuery.data?.total

  useEffect(() => {
    if (totalComments !== undefined) {
      onTotalChange?.(videoId, totalComments)
    }
  }, [onTotalChange, totalComments, videoId])

  const createMutation = useMutation({
    mutationFn: (text: string) =>
      commentsApi.create(videoId, { content: text, parent_id: replyTo?.id ?? null }),
    onSuccess: () => {
      setContent('')
      const parentId = replyTo?.id
      setReplyTo(null)
      void queryClient.invalidateQueries({ queryKey: ['comments', videoId] })
      void queryClient.invalidateQueries({ queryKey: ['videos', 'detail', videoId] })
      if (parentId) {
        void queryClient.invalidateQueries({ queryKey: commentKeys.replies(parentId) })
      }
      toast.success(parentId ? 'Đã gửi phản hồi.' : 'Đã đăng bình luận.')
    },
    onError: (err) => toast.error(getErrorMessage(err, 'Không thể gửi bình luận.')),
  })

  function handleSubmit(event: FormEvent): void {
    event.preventDefault()
    if (!isAuthenticated) {
      setAuthPrompt(true)
      return
    }
    const clean = content.trim()
    if (!clean) return
    createMutation.mutate(clean)
  }

  const subtitle = `${commentsQuery.data?.total ?? commentCount} bình luận`

  const footerContent = allowComments ? (
    <form onSubmit={handleSubmit} className="space-y-2">
      {replyTo && (
        <div className="flex items-center justify-between rounded-lg bg-surface-2 px-3 py-1.5 text-xs text-secondary">
          <span className="truncate">Đang trả lời: “{replyTo.content}”</span>
          <button
            type="button"
            onClick={() => setReplyTo(null)}
            className="ml-2 shrink-0 font-medium text-brand-hover hover:underline"
          >
            Hủy
          </button>
        </div>
      )}
      <div className="flex items-center gap-2">
        <Input
          value={content}
          onChange={(event) => setContent(event.target.value)}
          placeholder={isAuthenticated ? 'Viết bình luận của bạn…' : 'Đăng nhập để bình luận…'}
          disabled={!isAuthenticated || createMutation.isPending}
        />
        <Button
          type="submit"
          disabled={!content.trim()}
          isLoading={createMutation.isPending}
          aria-label="Gửi bình luận"
        >
          <Send className="size-4" />
        </Button>
      </div>
    </form>
  ) : (
    <p className="text-center text-xs text-muted">Tác giả đã tắt bình luận cho video này.</p>
  )

  const bodyContent = (
    <>
      {commentsQuery.isError && (
        <AlertBanner className="mb-3">
          {getErrorMessage(commentsQuery.error, 'Không tải được bình luận.')}
        </AlertBanner>
      )}

      {commentsQuery.isLoading ? (
        <div className="flex justify-center py-10">
          <Spinner label="Đang tải bình luận…" />
        </div>
      ) : (commentsQuery.data?.items ?? []).length === 0 ? (
        <div className="py-12 text-center">
          <p className="text-sm font-medium text-secondary">Chưa có bình luận nào</p>
          <p className="mt-1 text-xs text-muted">Hãy là người đầu tiên chia sẻ cảm nghĩ.</p>
        </div>
      ) : (
        <div className="space-y-5">
          {(commentsQuery.data?.items ?? []).map((comment) => (
            <CommentRow
              key={comment.id}
              comment={comment}
              videoId={videoId}
              onReply={(target) => setReplyTo(target)}
              onAuthRequired={() => setAuthPrompt(true)}
            />
          ))}
          <Pagination
            page={commentsQuery.data?.page ?? 1}
            totalPages={commentsQuery.data?.total_pages ?? 1}
            onPageChange={setPage}
            className="border-t-0 px-0 pt-2"
          />
        </div>
      )}
    </>
  )

  if (variant === 'panel') {
    if (!open) return null
    const displayCount = commentsQuery.data?.total ?? commentCount
    return (
      <>
        <div
          className="flex h-full w-full flex-col overflow-hidden rounded-2xl border border-border-subtle bg-surface-1 shadow-2xl"
          role="region"
          aria-label="Bình luận"
        >
          <div className="flex items-center justify-between gap-3 border-b border-border-subtle px-5 py-3.5">
            <div className="flex min-w-0 items-baseline gap-2">
              <h2 className="text-base font-bold text-primary">Bình luận</h2>
              <span className="text-xs font-medium tabular-nums text-secondary">{displayCount}</span>
            </div>
            <IconButton onClick={onClose} aria-label="Đóng bình luận">
              <X className="size-4" />
            </IconButton>
          </div>
          <div className="flex-1 overflow-y-auto px-5 py-4">{bodyContent}</div>
          <div className="border-t border-border-subtle px-5 py-3.5">{footerContent}</div>
        </div>

        <AuthPromptModal
          open={authPrompt}
          onClose={() => setAuthPrompt(false)}
          actionLabel="bình luận và tương tác"
        />
      </>
    )
  }

  return (
    <>
      <Drawer
        open={open}
        title="Bình luận"
        subtitle={subtitle}
        backdrop="none"
        onClose={onClose}
        footer={footerContent}
      >
        {bodyContent}
      </Drawer>

      <AuthPromptModal
        open={authPrompt}
        onClose={() => setAuthPrompt(false)}
        actionLabel="bình luận và tương tác"
      />
    </>
  )
}
