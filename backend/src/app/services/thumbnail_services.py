from app.core.constants import THUMBNAIL_DOWNLOAD_URL_EXPIRES_IN
from app.services.storage_services import StorageService


async def get_thumbnail_download_urls(
    storage_service: StorageService,
    thumbnail_paths: list[str | None],
) -> list[str | None]:
    storage_paths = list(
        dict.fromkeys(
            thumbnail_path
            for thumbnail_path in thumbnail_paths
            if thumbnail_path is not None
        )
    )
    signed_urls = await storage_service.generate_presigned_download_urls(
        keys=storage_paths,
        expires_in=THUMBNAIL_DOWNLOAD_URL_EXPIRES_IN,
    )
    return [
        signed_urls.get(thumbnail_path) if thumbnail_path is not None else None
        for thumbnail_path in thumbnail_paths
    ]
