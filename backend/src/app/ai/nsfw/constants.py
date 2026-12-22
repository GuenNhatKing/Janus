from pathlib import Path
from tempfile import gettempdir

from app.ai.nsfw.enums import NSFWAspectRatio
from app.core.constants import MAX_VIDEO_JOB_TRIES

MODEL_WEIGHTS_DIR = Path(__file__).parents[3] / "model-weights"
CHECKPOINT_PATH = MODEL_WEIGHTS_DIR / "resnet50_nsfw_best.pth"

MODEL_VERSION = "resnet50_nsfw_v1"
REVIEW_THRESHOLD = 0.60
BLOCK_THRESHOLD = 0.98

BATCH_SIZE = 32
MERGE_GAP_MS = 500

HASH_LOW = 12
HASH_HIGH = 45
DHASH_RESIZE_WIDTH = 17
DHASH_RESIZE_HEIGHT = 16

SSIM_THRESHOLD = 0.80
SSIM_GAUSSIAN_KERNEL_SIZE = 11
SSIM_GAUSSIAN_SIGMA = 1.5

PIXEL_VALUE_SCALE = 255.0
SSIM_C1 = (0.01 * PIXEL_VALUE_SCALE) ** 2
SSIM_C2 = (0.03 * PIXEL_VALUE_SCALE) ** 2

ASPECT_RATIO_TOLERANCE = 0.03
ASPECT_RATIO_VALUES: dict[str, float] = {
    NSFWAspectRatio.PORTRAIT.value: 9 / 16,
    NSFWAspectRatio.SQUARE.value: 1.0,
    NSFWAspectRatio.LANDSCAPE.value: 16 / 9,
}
TARGET_SIZES: dict[str, tuple[int, int]] = {
    NSFWAspectRatio.PORTRAIT.value: (320, 180),
    NSFWAspectRatio.SQUARE.value: (240, 240),
    NSFWAspectRatio.LANDSCAPE.value: (180, 320),
}

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

RESNET50_FEATURE_CHANNELS = 2048
CLASSIFIER_KERNEL_SIZE = 1

MIN_SCORE = 0.0
MAX_SCORE = 1.0
SCORE_PRECISION = "0.0001"

CUDA_DEVICE = "cuda"
CPU_DEVICE = "cpu"

NSFW_MODERATION_TASK = "process_nsfw_moderation"
NSFW_QUEUE_NAME = "janus:nsfw:queue"
NSFW_MAX_JOB_TRIES = MAX_VIDEO_JOB_TRIES
NSFW_JOB_TIMEOUT = 3600
NSFW_JOB_ERROR_MESSAGE_MAX_LENGTH = 4000
NSFW_MODERATOR_CONTEXT_KEY = "nsfw_moderator"

NSFW_TEMP_DIR = Path(gettempdir()) / "janus-nsfw"
NSFW_SOURCE_FILENAME = "source.mp4"
