from pathlib import Path
from tempfile import gettempdir

from app.core.constants import MAX_VIDEO_JOB_TRIES

MODEL_WEIGHTS_DIR = Path(__file__).parents[3] / "model-weights"
CHECKPOINT_PATH = MODEL_WEIGHTS_DIR / "slowfast_r50_violence_best.pth"

MODEL_VERSION = "slowfast_r50_violence_v1"
REVIEW_THRESHOLD = 0.20
BLOCK_THRESHOLD = 0.85

BATCH_SIZE = 4
NUM_FRAMES = 32
SAMPLING_RATE = 2
STRIDE_FRAMES = 32
ALPHA = 4
SHORT_SIDE = 256
CROP_SIZE = 224

IMAGENET_MEAN = (0.45, 0.45, 0.45)
IMAGENET_STD = (0.225, 0.225, 0.225)

MERGE_GAP_MS = 1000
MILLISECONDS_PER_SECOND = 1000
SCORE_PRECISION = "0.0001"

MIN_SCORE = 0.0
MAX_SCORE = 1.0

CPU_DEVICE = "cpu"
CUDA_DEVICE = "cuda"

VIOLENCE_MODERATION_TASK = "process_violence_moderation"
VIOLENCE_QUEUE_NAME = "janus:violence:queue"
VIOLENCE_MAX_JOB_TRIES = MAX_VIDEO_JOB_TRIES
VIOLENCE_JOB_TIMEOUT = 3600
VIOLENCE_MODERATOR_CONTEXT_KEY = "violence_moderator"

VIOLENCE_TEMP_DIR = Path(gettempdir()) / "janus-violence"
VIOLENCE_SOURCE_FILENAME = "source.mp4"
