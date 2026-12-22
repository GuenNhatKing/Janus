from pathlib import Path

MODEL_VERSION = "resnet50_nsfw_v1"
CHECKPOINT_PATH = Path("weights/resnet50_nsfw_best.pth")

REVIEW_THRESHOLD = 0.60
BLOCK_THRESHOLD = 0.98

BATCH_SIZE = 32
MERGE_GAP_MS = 500

HASH_LOW = 12
HASH_HIGH = 45
SSIM_THRESHOLD = 0.80
ASPECT_RATIO_TOLERANCE = 0.03

TARGET_SIZES: dict[str, tuple[int, int]] = {
    "9:16": (320, 180),
    "1:1": (240, 240),
    "16:9": (180, 320),
}

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)

NSFW_MODERATION_TASK = "process_nsfw_moderation"
NSFW_QUEUE_NAME = "janus:nsfw:queue"
NSFW_MAX_JOB_TRIES = 3
NSFW_JOB_TIMEOUT = 3600
