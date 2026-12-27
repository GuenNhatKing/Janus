from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str
    db_pool_size: int = 10
    db_max_overflow: int = 20

    redis_url: str = "redis://localhost:6379"
    redis_pool_max_connections: int = 20
    worker_heavy_queue_max_depth: int = 1
    worker_email_queue_max_depth: int = 10
    worker_node_name: str = ""
    worker_heartbeat_interval_seconds: int = 60
    worker_heartbeat_timeout_seconds: int = 150
    worker_offline_retention_seconds: int = 86_400
    worker_orphan_job_timeout_seconds: int = 180
    worker_running_job_timeout_seconds: int = 3900

    embedding_model_name: str = "BAAI/bge-m3"
    embedding_cache_dir: str = "/app/model-cache"
    embedding_max_cosine_distance: float = 0.5
    embedding_api_base_url: str = ""
    embedding_api_key: str = ""
    embedding_api_model: str = "@cf/baai/bge-m3"
    embedding_api_timeout_seconds: float = 5.0
    nsfw_image_threshold: float = 0.80
    gpu_min_free_vram_mb_nsfw: int = 256
    gpu_min_free_vram_mb_violence: int = 350
    gpu_min_free_vram_mb_audio: int = 512
    gpu_min_free_vram_mb_ocr: int = 450
    gpu_vram_defer_seconds: int = 10
    audio_asr_model_size: str = "small"
    audio_asr_language: str = "vi"
    audio_cache_dir: str = "/app/model-cache"
    ocr_frame_step: int = 1

    s3_access_key_id: str
    s3_secret_access_key: str
    s3_bucket_name: str
    s3_region: str
    s3_endpoint_url: str

    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    backend_cors_origins: list[str] = ["http://localhost:3000"]

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""


settings = Settings()
