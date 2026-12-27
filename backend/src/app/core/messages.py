from enum import Enum


class ValidationMessage(str, Enum):
    PASSWORD_NO_WHITESPACE = "Mật khẩu không được chứa khoảng trắng"
    PASSWORD_NO_UPPERCASE = "Mật khẩu phải chứa ít nhất một chữ cái viết hoa"
    PASSWORD_NO_LOWERCASE = "Mật khẩu phải chứa ít nhất một chữ cái viết thường"
    PASSWORD_NO_DIGIT = "Mật khẩu phải chứa ít nhất một chữ số"
    PASSWORD_NO_SPECIAL_CHARACTER = "Mật khẩu phải chứa ít nhất một ký tự đặc biệt"

    USERNAME_NO_WHITESPACE = "Tên đăng nhập không được chứa khoảng trắng"
    USERNAME_NO_SPECIAL_CHARACTER = "Tên đăng nhập không được chứa ký tự đặc biệt"

    DISPLAY_NAME_NO_LINE_BREAKS = (
        "Tên hiển thị không được chứa ký tự tab hoặc xuống dòng"
    )
    DISPLAY_NAME_NO_DIGIT = "Tên hiển thị không được chứa chữ số"
    DISPLAY_NAME_NO_SPECIAL_CHARACTER = "Tên hiển thị không được chứa ký tự đặc biệt"


class AuthMessage(str, Enum):
    EMAIL_ALREADY_EXISTS = "Email đã được sử dụng"
    USERNAME_ALREADY_EXISTS = "Username đã được sử dụng"
    INVALID_CREDENTIALS = "Username hoặc password không chính xác"
    ACCOUNT_INACTIVE = "Tài khoản đã bị vô hiệu hóa"
    EMAIL_NOT_VERIFIED = (
        "Tài khoản chưa xác thực email. Vui lòng xác thực email trước khi đăng nhập."
    )
    EMAIL_VERIFICATION_OTP_INVALID = "OTP không hợp lệ hoặc đã hết hạn"
    EMAIL_VERIFICATION_OTP_ATTEMPTS_EXCEEDED = (
        "Bạn đã nhập sai OTP quá số lần cho phép. Vui lòng yêu cầu mã mới."
    )
    EMAIL_VERIFICATION_OTP_COOLDOWN = (
        "Bạn vừa yêu cầu OTP. Vui lòng chờ trước khi yêu cầu mã mới."
    )
    EMAIL_DELIVERY_FAILED = "Không thể gửi email xác thực. Vui lòng thử lại."
    EMAIL_VERIFICATION_OTP_SENT = "Đã gửi mã OTP xác thực email"
    EMAIL_VERIFICATION_SUCCEEDED = "Xác thực email thành công"
    LOGOUT_SUCCEEDED = "Đăng xuất thành công"
    PASSWORD_CHANGED = "Đổi mật khẩu thành công"
    INVALID_TOKEN = "Token không hợp lệ hoặc đã hết hạn"
    INSUFFICIENT_PERMISSIONS = "Bạn không có quyền truy cập tài nguyên này"
    OLD_PASSWORD_INCORRECT = "Mật khẩu hiện tại không chính xác"


class UserMessage(str, Enum):
    NOT_FOUND = "Không tìm thấy người dùng"
    CANNOT_FOLLOW_SELF = "Bạn không thể theo dõi chính mình"
    AVATAR_UPLOAD_NOT_COMPLETED = "Không tìm thấy avatar đã tải lên"
    AVATAR_NOT_FOUND = "Người dùng chưa có avatar"
    AVATAR_UPLOAD_EMPTY = "Avatar tải lên không được để trống"
    AVATAR_TOO_LARGE = "Avatar vượt quá dung lượng tối đa 5 MiB"


class StorageMessage(str, Enum):
    UPLOAD_FAILED = "Không thể tải tệp lên kho lưu trữ"
    DOWNLOAD_FAILED = "Không thể tải tệp xuống từ kho lưu trữ"
    FILE_NOT_FOUND = "Tệp không tồn tại trên kho lưu trữ"
    PRESIGNED_UPLOAD_URL_FAILED = "Không thể tạo URL tải tệp lên"
    PRESIGNED_DOWNLOAD_URL_FAILED = "Không thể tạo URL tải tệp xuống"
    COPY_FAILED = "Không thể sao chép tệp trong kho lưu trữ"
    DELETE_FAILED = "Không thể xóa tệp khỏi kho lưu trữ"
    DELETE_BATCH_FAILED = "Không thể xóa hàng loạt tệp khỏi kho lưu trữ"
    LIST_FAILED = "Không thể lấy danh sách tệp từ kho lưu trữ"
    FILE_EXISTS_CHECK_FAILED = "Không thể kiểm tra tệp trong kho lưu trữ"


class VideoMessage(str, Enum):
    NOT_FOUND = "Không tìm thấy video"
    FORBIDDEN = "Bạn không có quyền thực hiện thao tác này"
    UPLOAD_NOT_COMPLETED = "Không tìm thấy file video đã tải lên"
    UPLOAD_EMPTY = "File video tải lên không được để trống"
    UPLOAD_ALREADY_CONFIRMED = "Upload đã được xác nhận trước đó"
    UPLOAD_COMPLETED = "Upload hoàn tất, video đang chờ chuyển mã"
    UPLOAD_URL_RENEWAL_NOT_ALLOWED = (
        "Chỉ có thể yêu cầu lại URL upload khi video đang ở trạng thái UPLOADING"
    )
    UPLOADING_JOB_NOT_FOUND = "Không tìm thấy upload job của video"
    INVALID_THUMBNAIL_PATH = "Đường dẫn thumbnail không hợp lệ"
    THUMBNAIL_NOT_FOUND = "Không tìm thấy thumbnail đã tải lên"
    THUMBNAIL_UPLOAD_EMPTY = "Ảnh bìa tải lên không được để trống"
    THUMBNAIL_TOO_LARGE = "Ảnh bìa vượt quá dung lượng tối đa 5 MiB"
    THUMBNAIL_UPDATE_NOT_ALLOWED = "Chỉ có thể thay thumbnail khi video đã được xuất bản"
    STORAGE_DELETE_FAILED = "Không thể xóa toàn bộ file của video khỏi kho lưu trữ"
    INVALID_UPDATE = "Dữ liệu cập nhật video không hợp lệ"
    LABEL_NOT_FOUND = "Không tìm thấy một hoặc nhiều nhãn"
    REPORT_ALREADY_EXISTS = "Bạn đã báo cáo video này"
    APPEAL_NOT_ALLOWED = "Chỉ có thể khiếu nại video đã bị từ chối"
    APPEAL_ALREADY_OPEN = "Video đã có đơn khiếu nại đang chờ xử lý"
    VIDEO_LIKED = "Đã thích video"
    VIDEO_UNLIKED = "Đã bỏ thích video"
    VIDEO_BOOKMARKED = "Đã lưu video"
    VIDEO_UNBOOKMARKED = "Đã bỏ lưu video"
    VIDEO_DELETED = "Xóa video thành công"
    PLAYBACK_NOT_READY = "Video chưa sẵn sàng để phát"
    INVALID_PLAYBACK_TOKEN = "Playback token không hợp lệ hoặc đã hết hạn"
    INVALID_PLAYLIST_PATH = "Đường dẫn playlist không hợp lệ"
    INVALID_HLS_PLAYLIST = "Nội dung HLS playlist không hợp lệ: {playlist}"
    PROCESSING_COMMAND_FAILED = "Lệnh xử lý video thất bại"
    VIDEO_STREAM_NOT_FOUND = "File không có video stream"
    VIDEO_DURATION_UNAVAILABLE = "Không đọc được thời lượng video"
    INVALID_VIDEO_DURATION = "Thời lượng video không hợp lệ"
    THUMBNAIL_EXTRACTION_FAILED = "Không thể trích xuất thumbnail"
    DURATION_EXCEEDED = "Video vượt quá 5 phút: {duration_ms} ms"
    HLS_PLAYLIST_INVALID = "HLS playlist lỗi: {playlist}"
    HLS_OBJECTS_DELETE_FAILED = "Không xóa được HLS objects: {failed}"
    TRANSCODING_JOB_INVALID = "Video hoặc transcoding job không còn hợp lệ"
    VIDEO_JOB_COMPLETION_DATA_NOT_FOUND = "Không tìm thấy dữ liệu để hoàn tất video job"
    VIDEO_DELETED_DURING_TRANSCODING = "Video đã bị xóa trong khi transcoding"


class AIModerationMessage(str, Enum):
    CHECKPOINT_NOT_FOUND = "Không tìm thấy NSFW model checkpoint: {path}"
    CHECKPOINT_LOAD_FAILED = "Không thể tải NSFW model checkpoint"
    INVALID_CHECKPOINT = "Cấu trúc NSFW model checkpoint không hợp lệ"
    CHECKPOINT_MODEL_MISMATCH = (
        "Trọng số NSFW checkpoint không khớp kiến trúc ResNet50FCN"
    )
    INVALID_TARGET_SIZES = "Metadata target_sizes trong NSFW checkpoint không hợp lệ"
    VIDEO_OPEN_FAILED = "Không thể mở video để kiểm duyệt NSFW: {path}"
    VIDEO_FPS_INVALID = (
        "Không đọc được FPS hợp lệ của video để gộp Evidence NSFW"
    )
    VIDEO_DIMENSIONS_INVALID = "Kích thước video không hợp lệ"
    VIDEO_ASPECT_RATIO_NOT_SUPPORTED = (
        "Tỷ lệ khung hình {width}x{height} không được hỗ trợ"
    )
    NO_VALID_FRAMES = "Không có frame hợp lệ để chạy NSFW inference"
    INVALID_THRESHOLDS = (
        "Ngưỡng yêu cầu 0.0 <= review_threshold < block_threshold <= 1.0"
    )
    INVALID_IMAGE_THRESHOLD = "Ngưỡng duyệt ảnh NSFW yêu cầu 0.0 < threshold <= 1.0"
    IMAGE_DECODE_FAILED = "Tệp hình ảnh không hợp lệ hoặc bị hỏng"
    INVALID_BATCH_SIZE = "Batch size phải lớn hơn 0"
    INVALID_MERGE_GAP = "Khoảng cách gom Evidence phải lớn hơn 0"
    MODEL_VERSION_REQUIRED = "Model version không được để trống"
    VIDEO_NOT_FOUND = "Không tìm thấy video để chạy AI moderation"
    MODERATION_NOT_FOUND = "Không tìm thấy bản ghi AI moderation"
    MODERATION_JOB_INVALID = "AI moderation job không còn hợp lệ"
    MODERATION_COMPLETION_DATA_NOT_FOUND = (
        "Không tìm thấy dữ liệu để hoàn tất AI moderation"
    )
    VIDEO_ALREADY_FAILED = "Video đã thất bại do một AI moderation khác"

    VIOLENCE_CHECKPOINT_NOT_FOUND = (
        "Không tìm thấy Violence model checkpoint: {path}"
    )
    VIOLENCE_CHECKPOINT_LOAD_FAILED = "Không thể tải Violence model checkpoint"
    INVALID_VIOLENCE_CHECKPOINT = (
        "Cấu trúc Violence model checkpoint không hợp lệ"
    )
    VIOLENCE_CHECKPOINT_MODEL_MISMATCH = (
        "Trọng số checkpoint không khớp kiến trúc SlowFast R50 Violence"
    )
    VIOLENCE_VIDEO_OPEN_FAILED = (
        "Không thể mở video để kiểm duyệt Violence: {path}"
    )
    VIOLENCE_VIDEO_FPS_INVALID = (
        "Không đọc được FPS hợp lệ của video để lấy mẫu Violence"
    )
    VIOLENCE_VIDEO_DIMENSIONS_INVALID = "Kích thước frame Violence không hợp lệ"
    VIOLENCE_NO_VALID_CLIPS = "Không có clip hợp lệ để chạy Violence inference"
    INVALID_VIOLENCE_THRESHOLDS = (
        "Ngưỡng Violence yêu cầu "
        "0.0 <= review_threshold < block_threshold <= 1.0"
    )
    INVALID_VIOLENCE_CLIP_CONFIGURATION = (
        "Cấu hình lấy mẫu clip SlowFast không hợp lệ"
    )

    GPU_NOT_AVAILABLE = (
        "Không phát hiện GPU CUDA khả dụng để chạy tác vụ kiểm duyệt AI"
    )
    GPU_INSUFFICIENT_VRAM = (
        "GPU không đủ VRAM trống ({free_mb} MiB < {required_mb} MiB)"
    )
    AUDIO_CHECKPOINT_NOT_FOUND = (
        "Không tìm thấy Audio model checkpoint: {path}"
    )
    AUDIO_CHECKPOINT_LOAD_FAILED = "Không thể tải Audio model checkpoint"
    INVALID_AUDIO_CHECKPOINT = "Cấu trúc Audio model checkpoint không hợp lệ"
    AUDIO_CHECKPOINT_MODEL_MISMATCH = (
        "Trọng số checkpoint không khớp kiến trúc Audio Text Classifier"
    )
    AUDIO_VIDEO_OPEN_FAILED = (
        "Không thể mở video để kiểm duyệt âm thanh: {path}"
    )
    AUDIO_EXTRACTION_FAILED = "Không thể tách luồng âm thanh từ video"
    AUDIO_ASR_INIT_FAILED = "Không thể khởi tạo mô hình nhận dạng giọng nói ASR"
    INVALID_AUDIO_THRESHOLDS = (
        "Ngưỡng Audio yêu cầu "
        "0.0 <= review_threshold < block_threshold <= 1.0"
    )
    INVALID_AUDIO_CONFIGURATION = "Cấu hình kiểm duyệt âm thanh không hợp lệ"

    OCR_MODEL_NOT_FOUND = "Không tìm thấy tệp model OCR: {path}"
    OCR_ENGINE_INIT_FAILED = "Không thể khởi tạo mô hình OCR ONNX"
    OCR_VIDEO_OPEN_FAILED = (
        "Không thể mở video để kiểm duyệt chữ trên khung hình: {path}"
    )
    OCR_VIDEO_FPS_INVALID = (
        "Không đọc được FPS hợp lệ của video để kiểm duyệt OCR"
    )
    OCR_VIDEO_DIMENSIONS_INVALID = (
        "Kích thước khung hình video không hợp lệ để chạy OCR"
    )
    INVALID_OCR_THRESHOLDS = (
        "Ngưỡng OCR yêu cầu 0.0 <= review_threshold < block_threshold <= 1.0"
    )
    INVALID_OCR_CONFIGURATION = "Cấu hình kiểm duyệt OCR không hợp lệ"


class LabelMessage(str, Enum):
    ALREADY_EXISTS = "Tên hoặc slug nhãn đã được sử dụng"


class CommentMessage(str, Enum):
    NOT_FOUND = "Không tìm thấy bình luận"
    INVALID_PARENT = "Bình luận trả lời phải trỏ đến bình luận gốc thuộc cùng video"
    COMMENTS_DISABLED = "Video không cho phép bình luận"
    REPORT_ALREADY_EXISTS = "Bạn đã báo cáo bình luận này"
    COMMENT_DELETED = "Xóa bình luận thành công"
    COMMENT_LIKED = "Đã thích bình luận"
    COMMENT_UNLIKED = "Đã bỏ thích bình luận"


class ModerationMessage(str, Enum):
    VIDEO_NOT_PENDING_REVIEW = "Video không nằm trong hàng đợi kiểm duyệt"
    VIDEO_ALREADY_CLAIMED = "Video đang được moderator khác nhận duyệt"
    VIDEO_NOT_CLAIMED = "Video chưa được nhận kiểm duyệt"
    CLAIM_PERMISSION_DENIED = (
        "Chỉ moderator đang nhận duyệt mới được nhả hoặc duyệt video"
    )
    VIDEO_ALREADY_REVIEWED = "Video đã được kiểm duyệt"
    REJECT_REASON_REQUIRED = "Vui lòng cung cấp lý do khi từ chối video"
    REJECT_REASON_NOT_ALLOWED = "Không cung cấp lý do từ chối khi duyệt video"
    REPORT_NOT_FOUND = "Không tìm thấy báo cáo video"
    REPORT_ALREADY_PROCESSED = "Báo cáo video đã được xử lý"
    APPEAL_NOT_FOUND = "Không tìm thấy khiếu nại video"
    APPEAL_ALREADY_DECIDED = "Khiếu nại video đã được quyết định"
    CANNOT_REVIEW_OWN_REJECTION = (
        "Bạn không thể xử lý khiếu nại của video do chính bạn đã từ chối"
    )
    CANNOT_MODERATE_OWN_CONTENT = (
        "Bạn không thể kiểm duyệt nội dung của chính mình"
    )
    COMMENT_HIDDEN = "Ẩn bình luận vi phạm thành công"


class UserEnforcementMessage(str, Enum):
    ONLY_ONE_CONTEXT = "Chỉ được liên kết một video hoặc một bình luận"
    INVALID_CONTEXT = "Video hoặc bình luận không thuộc người dùng này"
    COMMENT_REMOVED_REASON = "Moderator đã xác nhận bình luận vi phạm quy định cộng đồng"
    VIDEO_REPORT_REJECTED_REASON = (
        "Moderator đã xác nhận video vi phạm quy định cộng đồng từ báo cáo người dùng"
    )
    USER_SUSPENDED = "Bạn đang bị đình chỉ quyền đăng video và bình luận đến {expires_at}"


class AdminMessage(str, Enum):
    JOB_NOT_FOUND = "Không tìm thấy video job"
    JOB_RETRY_NOT_ALLOWED = (
        "Không thể retry job ở trạng thái hiện tại hoặc video đã bị xóa"
    )
    JOB_RETRY_SCHEDULED = "Đã tạo yêu cầu retry job"
    JOBS_BULK_RETRY_SCHEDULED = "Đã tạo yêu cầu chạy lại {count} video job"
    JOBS_BULK_RETRY_EMPTY = "Không có video job thất bại nào đủ điều kiện để chạy lại"


class NotificationMessage(str, Enum):
    NOT_FOUND = "Không tìm thấy thông báo"
    DELETED = "Xóa thông báo thành công"
    MARKED_ALL_READ = "Đã đánh dấu tất cả thông báo là đã đọc"
