from enum import Enum


class NSFWModelClass(str, Enum):
    ADULT = "adult"
    NORMAL = "normal"


class NSFWAspectRatio(str, Enum):
    PORTRAIT = "9:16"
    SQUARE = "1:1"
    LANDSCAPE = "16:9"


class NSFWFrameFilterReason(str, Enum):
    FIRST_FRAME = "first_frame"
    HASH_HIGH = "hash_high"
    SSIM_BELOW_THRESHOLD = "ssim_below_thresh"
