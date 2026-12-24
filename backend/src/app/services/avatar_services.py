from app.core.constants import (
    AVATAR_DOWNLOAD_URL_EXPIRES_IN,
)
from app.services.storage_services import StorageService


async def get_avatar_download_urls(
    storage_service: StorageService,
    avatar_urls: list[str | None],
) -> list[str | None]:
    storage_paths = list(
        dict.fromkeys(
            avatar_url
            for avatar_url in avatar_urls
            if avatar_url is not None
            and avatar_url.startswith("avatars/")
        )
    )
    signed_urls = await storage_service.generate_presigned_download_urls(
        keys=storage_paths,
        expires_in=AVATAR_DOWNLOAD_URL_EXPIRES_IN,
    )
    return [
        signed_urls.get(avatar_url, avatar_url) if avatar_url is not None else None
        for avatar_url in avatar_urls
    ]
