export const UserRole = {
  USER: 'USER',
  MODERATOR: 'MODERATOR',
  ADMIN: 'ADMIN',
  SUPER_ADMIN: 'SUPER_ADMIN',
} as const
export type UserRole = (typeof UserRole)[keyof typeof UserRole]

export const AdminAssignableRole = {
  USER: 'USER',
  MODERATOR: 'MODERATOR',
  ADMIN: 'ADMIN',
} as const
export type AdminAssignableRole = (typeof AdminAssignableRole)[keyof typeof AdminAssignableRole]

export const VideoStatus = {
  UPLOADING: 'UPLOADING',
  TRANSCODING: 'TRANSCODING',
  AI_MODERATING: 'AI_MODERATING',
  PROCESSING: 'PROCESSING',
  PENDING_REVIEW: 'PENDING_REVIEW',
  PUBLISHED: 'PUBLISHED',
  REJECTED: 'REJECTED',
  FAILED: 'FAILED',
} as const
export type VideoStatus = (typeof VideoStatus)[keyof typeof VideoStatus]

export const VideoVisibility = {
  PUBLIC: 'PUBLIC',
  PRIVATE: 'PRIVATE',
} as const
export type VideoVisibility = (typeof VideoVisibility)[keyof typeof VideoVisibility]

export const AIModerationCategory = {
  NSFW: 'NSFW',
  VIOLENCE: 'VIOLENCE',
  AUDIO: 'AUDIO',
  OCR: 'OCR',
} as const
export type AIModerationCategory = (typeof AIModerationCategory)[keyof typeof AIModerationCategory]

export const AIModerationStatus = {
  PENDING: 'PENDING',
  RUNNING: 'RUNNING',
  ALLOW: 'ALLOW',
  REVIEW: 'REVIEW',
  BLOCK: 'BLOCK',
  FAILED: 'FAILED',
} as const
export type AIModerationStatus = (typeof AIModerationStatus)[keyof typeof AIModerationStatus]

export const JobName = {
  UPLOADING: 'UPLOADING',
  TRANSCODING: 'TRANSCODING',
  NSFW_MODERATING: 'NSFW_MODERATING',
  VIOLENCE_MODERATING: 'VIOLENCE_MODERATING',
  AUDIO_MODERATING: 'AUDIO_MODERATING',
  OCR_MODERATING: 'OCR_MODERATING',
} as const
export type JobName = (typeof JobName)[keyof typeof JobName]

export const JobStatus = {
  PENDING: 'PENDING',
  RUNNING: 'RUNNING',
  SUCCEEDED: 'SUCCEEDED',
  FAILED: 'FAILED',
} as const
export type JobStatus = (typeof JobStatus)[keyof typeof JobStatus]

export const WorkerType = {
  DISPATCHER: 'DISPATCHER',
  VIDEO_TRANSCODER: 'VIDEO_TRANSCODER',
  NSFW_MODERATOR: 'NSFW_MODERATOR',
  VIOLENCE_MODERATOR: 'VIOLENCE_MODERATOR',
  AUDIO_MODERATOR: 'AUDIO_MODERATOR',
  OCR_MODERATOR: 'OCR_MODERATOR',
  VIDEO_EMBEDDING: 'VIDEO_EMBEDDING',
  WEB_WORKER: 'WEB_WORKER',
  EMAIL_WORKER: 'EMAIL_WORKER',
} as const
export type WorkerType = (typeof WorkerType)[keyof typeof WorkerType]

export const WorkerStatus = {
  IDLE: 'IDLE',
  BUSY: 'BUSY',
  OFFLINE: 'OFFLINE',
} as const
export type WorkerStatus = (typeof WorkerStatus)[keyof typeof WorkerStatus]

export const ReportStatus = {
  OPEN: 'OPEN',
  RESOLVED: 'RESOLVED',
  DISMISSED: 'DISMISSED',
} as const
export type ReportStatus = (typeof ReportStatus)[keyof typeof ReportStatus]

export const ReportResolutionStatus = {
  RESOLVED: 'RESOLVED',
  DISMISSED: 'DISMISSED',
} as const
export type ReportResolutionStatus =
  (typeof ReportResolutionStatus)[keyof typeof ReportResolutionStatus]

export const ModerationStatus = {
  APPROVE: 'APPROVE',
  REJECT: 'REJECT',
} as const
export type ModerationStatus = (typeof ModerationStatus)[keyof typeof ModerationStatus]

export const AppealStatus = {
  OPEN: 'OPEN',
  APPROVED: 'APPROVED',
  REJECTED: 'REJECTED',
} as const
export type AppealStatus = (typeof AppealStatus)[keyof typeof AppealStatus]

export const AppealDecisionStatus = {
  APPROVED: 'APPROVED',
  REJECTED: 'REJECTED',
} as const
export type AppealDecisionStatus = (typeof AppealDecisionStatus)[keyof typeof AppealDecisionStatus]

export const UserModerationActionType = {
  VIDEO_REJECTED: 'VIDEO_REJECTED',
  COMMENT_REMOVED: 'COMMENT_REMOVED',
  WARNING: 'WARNING',
  SUSPENSION: 'SUSPENSION',
} as const
export type UserModerationActionType =
  (typeof UserModerationActionType)[keyof typeof UserModerationActionType]

export const UserSuspensionDuration = {
  THREE_DAYS: 3,
  SEVEN_DAYS: 7,
  FOURTEEN_DAYS: 14,
  THIRTY_DAYS: 30,
} as const
export type UserSuspensionDuration =
  (typeof UserSuspensionDuration)[keyof typeof UserSuspensionDuration]

export const VideoViolationType = {
  SEXUAL_OR_NUDITY: 'SEXUAL_OR_NUDITY',
  VIOLENCE_OR_GRAPHIC: 'VIOLENCE_OR_GRAPHIC',
  ILLEGAL_ACTS_OR_VICES: 'ILLEGAL_ACTS_OR_VICES',
  FAKE_NEWS_OR_MISINFORMATION: 'FAKE_NEWS_OR_MISINFORMATION',
  HARASSMENT_OR_DEFAMATION: 'HARASSMENT_OR_DEFAMATION',
  COPYRIGHT_INFRINGEMENT: 'COPYRIGHT_INFRINGEMENT',
  TRADEMARK_OR_RIGHTS_VIOLATION: 'TRADEMARK_OR_RIGHTS_VIOLATION',
  MISLEADING_ADVERTISING: 'MISLEADING_ADVERTISING',
} as const
export type VideoViolationType = (typeof VideoViolationType)[keyof typeof VideoViolationType]

export const AuditAction = {
  VIDEO_CLAIMED: 'VIDEO_CLAIMED',
  VIDEO_RELEASED: 'VIDEO_RELEASED',
  VIDEO_APPROVED: 'VIDEO_APPROVED',
  VIDEO_REJECTED: 'VIDEO_REJECTED',
  COMMENT_REMOVED: 'COMMENT_REMOVED',
  VIDEO_REPORT_RESOLVED: 'VIDEO_REPORT_RESOLVED',
  VIDEO_REPORT_DISMISSED: 'VIDEO_REPORT_DISMISSED',
  APPEAL_APPROVED: 'APPEAL_APPROVED',
  APPEAL_REJECTED: 'APPEAL_REJECTED',
  USER_WARNED: 'USER_WARNED',
  USER_SUSPENDED: 'USER_SUSPENDED',
  USER_UPDATED: 'USER_UPDATED',
  USER_DELETED: 'USER_DELETED',
  VIDEO_DELETED: 'VIDEO_DELETED',
  JOB_RETRIED: 'JOB_RETRIED',
  LABEL_CREATED: 'LABEL_CREATED',
  LABEL_UPDATED: 'LABEL_UPDATED',
  LABEL_DELETED: 'LABEL_DELETED',
} as const
export type AuditAction = (typeof AuditAction)[keyof typeof AuditAction]

export const AuditTargetType = {
  USER: 'USER',
  VIDEO: 'VIDEO',
  VIDEO_COMMENT: 'VIDEO_COMMENT',
  VIDEO_REPORT: 'VIDEO_REPORT',
  VIDEO_APPEAL: 'VIDEO_APPEAL',
  VIDEO_JOB: 'VIDEO_JOB',
  LABEL: 'LABEL',
} as const
export type AuditTargetType = (typeof AuditTargetType)[keyof typeof AuditTargetType]

export type BadgeTone = 'neutral' | 'brand' | 'accent' | 'success' | 'warning' | 'danger' | 'info'

export interface EnumMeta {
  label: string
  tone: BadgeTone
}

export const ROLE_META: Record<UserRole, EnumMeta> = {
  USER: { label: 'Người dùng', tone: 'neutral' },
  MODERATOR: { label: 'Kiểm duyệt viên', tone: 'accent' },
  ADMIN: { label: 'Quản trị viên', tone: 'info' },
  SUPER_ADMIN: { label: 'Siêu quản trị', tone: 'brand' },
}

export const VIDEO_STATUS_META: Record<VideoStatus, EnumMeta> = {
  UPLOADING: { label: 'Đang tải lên', tone: 'info' },
  TRANSCODING: { label: 'Đang chuyển mã', tone: 'warning' },
  AI_MODERATING: { label: 'AI đang duyệt', tone: 'warning' },
  PROCESSING: { label: 'Đang xử lý', tone: 'warning' },
  PENDING_REVIEW: { label: 'Chờ hậu kiểm', tone: 'warning' },
  PUBLISHED: { label: 'Đã xuất bản', tone: 'success' },
  REJECTED: { label: 'Bị từ chối', tone: 'danger' },
  FAILED: { label: 'Xử lý lỗi', tone: 'danger' },
}

export const VISIBILITY_META: Record<VideoVisibility, EnumMeta> = {
  PUBLIC: { label: 'Công khai', tone: 'success' },
  PRIVATE: { label: 'Riêng tư', tone: 'neutral' },
}

export const JOB_NAME_LABEL: Record<JobName, string> = {
  UPLOADING: 'Tải lên',
  TRANSCODING: 'Chuyển mã HLS',
  NSFW_MODERATING: 'Kiểm duyệt NSFW',
  VIOLENCE_MODERATING: 'Kiểm duyệt bạo lực',
  AUDIO_MODERATING: 'Kiểm duyệt âm thanh',
  OCR_MODERATING: 'Kiểm duyệt chữ trên video (OCR)',
}

export const JOB_STATUS_META: Record<JobStatus, EnumMeta> = {
  PENDING: { label: 'Đang chờ', tone: 'neutral' },
  RUNNING: { label: 'Đang chạy', tone: 'info' },
  SUCCEEDED: { label: 'Thành công', tone: 'success' },
  FAILED: { label: 'Thất bại', tone: 'danger' },
}

export const WORKER_TYPE_LABEL: Record<WorkerType, string> = {
  DISPATCHER: 'Dispatcher (Outbox)',
  VIDEO_TRANSCODER: 'Xử lý video (HLS)',
  NSFW_MODERATOR: 'Kiểm duyệt NSFW',
  VIOLENCE_MODERATOR: 'Kiểm duyệt bạo lực',
  AUDIO_MODERATOR: 'Kiểm duyệt âm thanh',
  OCR_MODERATOR: 'Kiểm duyệt chữ trên video (OCR)',
  VIDEO_EMBEDDING: 'Đồng bộ Embedding',
  WEB_WORKER: 'Web Worker',
  EMAIL_WORKER: 'Email Worker',
}

export const WORKER_STATUS_META: Record<WorkerStatus, EnumMeta> = {
  IDLE: { label: 'Nhàn rỗi', tone: 'success' },
  BUSY: { label: 'Đang xử lý', tone: 'info' },
  OFFLINE: { label: 'Ngắt kết nối', tone: 'danger' },
}

export const AI_CATEGORY_LABEL: Record<AIModerationCategory, string> = {
  NSFW: 'Nội dung nhạy cảm (NSFW)',
  VIOLENCE: 'Hành vi bạo lực (Violence)',
  AUDIO: 'Âm thanh & lời thoại (Audio)',
  OCR: 'Chữ trên video (OCR)',
}

export const AI_STATUS_META: Record<AIModerationStatus, EnumMeta> = {
  PENDING: { label: 'Chờ duyệt', tone: 'neutral' },
  RUNNING: { label: 'Đang chạy', tone: 'info' },
  ALLOW: { label: 'An toàn (ALLOW)', tone: 'success' },
  REVIEW: { label: 'Cần hậu kiểm (REVIEW)', tone: 'warning' },
  BLOCK: { label: 'Vi phạm (BLOCK)', tone: 'danger' },
  FAILED: { label: 'Lỗi (FAILED)', tone: 'danger' },
}

export const REPORT_STATUS_META: Record<ReportStatus, EnumMeta> = {
  OPEN: { label: 'Đang mở', tone: 'warning' },
  RESOLVED: { label: 'Đã xử lý', tone: 'success' },
  DISMISSED: { label: 'Đã bác bỏ', tone: 'neutral' },
}

export const APPEAL_STATUS_META: Record<AppealStatus, EnumMeta> = {
  OPEN: { label: 'Đang chờ', tone: 'warning' },
  APPROVED: { label: 'Chấp thuận', tone: 'success' },
  REJECTED: { label: 'Từ chối', tone: 'danger' },
}

export const MODERATION_STATUS_META: Record<ModerationStatus, EnumMeta> = {
  APPROVE: { label: 'Duyệt đăng', tone: 'success' },
  REJECT: { label: 'Từ chối', tone: 'danger' },
}

export const USER_ACTION_META: Record<UserModerationActionType, EnumMeta> = {
  VIDEO_REJECTED: { label: 'Từ chối video', tone: 'danger' },
  COMMENT_REMOVED: { label: 'Ẩn bình luận', tone: 'warning' },
  WARNING: { label: 'Cảnh cáo', tone: 'accent' },
  SUSPENSION: { label: 'Đình chỉ', tone: 'danger' },
}

export const VIOLATION_TYPE_LABEL: Record<VideoViolationType, string> = {
  SEXUAL_OR_NUDITY: 'Nội dung nhạy cảm / khỏa thân',
  VIOLENCE_OR_GRAPHIC: 'Bạo lực / hình ảnh gây sốc',
  ILLEGAL_ACTS_OR_VICES: 'Hành vi phạm pháp / tệ nạn',
  FAKE_NEWS_OR_MISINFORMATION: 'Tin giả / thông tin sai lệch',
  HARASSMENT_OR_DEFAMATION: 'Quấy rối / xúc phạm danh dự',
  COPYRIGHT_INFRINGEMENT: 'Vi phạm bản quyền',
  TRADEMARK_OR_RIGHTS_VIOLATION: 'Xâm phạm nhãn hiệu / quyền khác',
  MISLEADING_ADVERTISING: 'Quảng cáo sai sự thật',
}

export const AUDIT_ACTION_LABEL: Record<AuditAction, string> = {
  VIDEO_CLAIMED: 'Nhận duyệt video',
  VIDEO_RELEASED: 'Nhả video',
  VIDEO_APPROVED: 'Duyệt đăng video',
  VIDEO_REJECTED: 'Từ chối video',
  COMMENT_REMOVED: 'Ẩn bình luận',
  VIDEO_REPORT_RESOLVED: 'Xử lý báo cáo video',
  VIDEO_REPORT_DISMISSED: 'Bác bỏ báo cáo video',
  APPEAL_APPROVED: 'Chấp thuận khiếu nại',
  APPEAL_REJECTED: 'Từ chối khiếu nại',
  USER_WARNED: 'Cảnh cáo người dùng',
  USER_SUSPENDED: 'Đình chỉ người dùng',
  USER_UPDATED: 'Cập nhật tài khoản',
  USER_DELETED: 'Xóa tài khoản',
  VIDEO_DELETED: 'Xóa video',
  JOB_RETRIED: 'Chạy lại tác vụ',
  LABEL_CREATED: 'Tạo nhãn',
  LABEL_UPDATED: 'Cập nhật nhãn',
  LABEL_DELETED: 'Xóa nhãn',
}

export const AUDIT_TARGET_LABEL: Record<AuditTargetType, string> = {
  USER: 'Người dùng',
  VIDEO: 'Video',
  VIDEO_COMMENT: 'Bình luận',
  VIDEO_REPORT: 'Báo cáo video',
  VIDEO_APPEAL: 'Khiếu nại',
  VIDEO_JOB: 'Tác vụ video',
  LABEL: 'Nhãn',
}

export function isStaffRole(role?: UserRole | null): boolean {
  return role === UserRole.MODERATOR || role === UserRole.ADMIN || role === UserRole.SUPER_ADMIN
}

export function isAdminRole(role?: UserRole | null): boolean {
  return role === UserRole.ADMIN || role === UserRole.SUPER_ADMIN
}

export function isPendingVideoStatus(status: VideoStatus): boolean {
  return (
    status === VideoStatus.UPLOADING ||
    status === VideoStatus.TRANSCODING ||
    status === VideoStatus.AI_MODERATING ||
    status === VideoStatus.PROCESSING
  )
}

export const NotificationCategory = {
  VIDEO_STATUS: 'VIDEO_STATUS',
  IMAGE_MODERATION: 'IMAGE_MODERATION',
  APPEAL: 'APPEAL',
  MODERATION_AND_VIOLATION: 'MODERATION_AND_VIOLATION',
  SOCIAL: 'SOCIAL',
} as const
export type NotificationCategory = (typeof NotificationCategory)[keyof typeof NotificationCategory]

export const NotificationType = {
  VIDEO_PUBLISHED: 'VIDEO_PUBLISHED',
  VIDEO_PENDING_REVIEW: 'VIDEO_PENDING_REVIEW',
  VIDEO_REJECTED: 'VIDEO_REJECTED',
  VIDEO_FAILED: 'VIDEO_FAILED',
  THUMBNAIL_APPROVED: 'THUMBNAIL_APPROVED',
  THUMBNAIL_REJECTED: 'THUMBNAIL_REJECTED',
  AVATAR_APPROVED: 'AVATAR_APPROVED',
  AVATAR_REJECTED: 'AVATAR_REJECTED',
  APPEAL_APPROVED: 'APPEAL_APPROVED',
  APPEAL_REJECTED: 'APPEAL_REJECTED',
  COMMENT_REMOVED: 'COMMENT_REMOVED',
  USER_WARNED: 'USER_WARNED',
  USER_SUSPENDED: 'USER_SUSPENDED',
  VIDEO_DELETED: 'VIDEO_DELETED',
  NEW_FOLLOWER: 'NEW_FOLLOWER',
  VIDEO_COMMENTED: 'VIDEO_COMMENTED',
  COMMENT_REPLIED: 'COMMENT_REPLIED',
  VIDEO_LIKED: 'VIDEO_LIKED',
  COMMENT_LIKED: 'COMMENT_LIKED',
} as const
export type NotificationType = (typeof NotificationType)[keyof typeof NotificationType]

export const NOTIFICATION_CATEGORY_LABEL: Record<NotificationCategory, string> = {
  VIDEO_STATUS: 'Video',
  IMAGE_MODERATION: 'Ảnh tải lên',
  APPEAL: 'Khiếu nại',
  MODERATION_AND_VIOLATION: 'Vi phạm & Quản trị',
  SOCIAL: 'Tương tác',
}

export const NOTIFICATION_CATEGORY_META: Record<NotificationCategory, EnumMeta> = {
  VIDEO_STATUS: { label: 'Video', tone: 'info' },
  IMAGE_MODERATION: { label: 'Ảnh tải lên', tone: 'accent' },
  APPEAL: { label: 'Khiếu nại', tone: 'warning' },
  MODERATION_AND_VIOLATION: { label: 'Vi phạm', tone: 'danger' },
  SOCIAL: { label: 'Tương tác', tone: 'brand' },
}
