import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO, TypedDict

import aioboto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.core.exceptions import StorageError, StorageFileNotFoundException
from app.core.messages import StorageMessage

logger = logging.getLogger(__name__)

S3_CONFIG = Config(
    signature_version="s3v4",
    s3={"addressing_style": "path"},
    retries={"max_attempts": 3, "mode": "standard"},
)

DELETE_BATCH_SIZE = 1000


class StorageFile(TypedDict):
    key: str
    size: int
    last_modified: datetime
    etag: str


class StorageService:
    def __init__(self) -> None:
        self.session = aioboto3.Session()

    @asynccontextmanager
    async def _get_s3_client(self) -> AsyncGenerator[Any]:
        async with self.session.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=settings.s3_secret_access_key,
            region_name=settings.s3_region,
            config=S3_CONFIG,
        ) as client:
            yield client

    @staticmethod
    def _is_not_found_error(exc: ClientError) -> bool:
        error_code = exc.response.get("Error", {}).get("Code")
        status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        return error_code in {"404", "NoSuchKey", "NotFound"} or status_code == 404

    async def upload_bytes(
        self,
        key: str,
        data: bytes | str,
        content_type: str = "application/octet-stream",
    ) -> str:
        body = data.encode("utf-8") if isinstance(data, str) else data

        try:
            async with self._get_s3_client() as s3:
                await s3.put_object(
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                    Body=body,
                    ContentType=content_type,
                )
            return key
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể upload object: %s", key)
            raise StorageError(StorageMessage.UPLOAD_FAILED.value) from exc

    async def upload_file_stream(
        self,
        key: str,
        file_obj: BinaryIO,
        content_type: str = "application/octet-stream",
    ) -> str:
        try:
            async with self._get_s3_client() as s3:
                await s3.upload_fileobj(
                    Fileobj=file_obj,
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                    ExtraArgs={"ContentType": content_type},
                )
            return key
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể upload stream: %s", key)
            raise StorageError(StorageMessage.UPLOAD_FAILED.value) from exc

    async def download_file(self, key: str, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            async with self._get_s3_client() as s3:
                await s3.download_file(
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                    Filename=str(destination),
                )
            return destination
        except ClientError as exc:
            if self._is_not_found_error(exc):
                raise StorageFileNotFoundException(key) from exc
            logger.exception("Không thể download object: %s", key)
            raise StorageError(StorageMessage.DOWNLOAD_FAILED.value) from exc
        except BotoCoreError as exc:
            logger.exception("Không thể download object: %s", key)
            raise StorageError(StorageMessage.DOWNLOAD_FAILED.value) from exc

    async def download_bytes(self, key: str) -> bytes:
        try:
            async with self._get_s3_client() as s3:
                response = await s3.get_object(
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                )
                async with response["Body"] as stream:
                    return await stream.read()
        except ClientError as exc:
            if self._is_not_found_error(exc):
                raise StorageFileNotFoundException(key) from exc

            logger.exception("Không thể download object: %s", key)
            raise StorageError(StorageMessage.DOWNLOAD_FAILED.value) from exc
        except BotoCoreError as exc:
            logger.exception("Không thể download object: %s", key)
            raise StorageError(StorageMessage.DOWNLOAD_FAILED.value) from exc

    async def generate_presigned_upload_url(
        self,
        key: str,
        content_type: str,
        expires_in: int = 600,
    ) -> str:
        try:
            async with self._get_s3_client() as s3:
                return await s3.generate_presigned_url(
                    ClientMethod="put_object",
                    Params={
                        "Bucket": settings.s3_bucket_name,
                        "Key": key,
                        "ContentType": content_type,
                    },
                    ExpiresIn=expires_in,
                )
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể tạo presigned upload URL: %s", key)
            raise StorageError(
                StorageMessage.PRESIGNED_UPLOAD_URL_FAILED.value
            ) from exc

    async def copy_file(self, source_key: str, destination_key: str) -> None:
        try:
            async with self._get_s3_client() as s3:
                await s3.copy_object(
                    Bucket=settings.s3_bucket_name,
                    Key=destination_key,
                    CopySource={
                        "Bucket": settings.s3_bucket_name,
                        "Key": source_key,
                    },
                )
        except (BotoCoreError, ClientError) as exc:
            logger.exception(
                "Không thể sao chép object: %s -> %s",
                source_key,
                destination_key,
            )
            raise StorageError(StorageMessage.COPY_FAILED.value) from exc

    async def generate_presigned_download_url(
        self,
        key: str,
        expires_in: int = 3600,
    ) -> str:
        try:
            async with self._get_s3_client() as s3:
                return await s3.generate_presigned_url(
                    ClientMethod="get_object",
                    Params={"Bucket": settings.s3_bucket_name, "Key": key},
                    ExpiresIn=expires_in,
                )
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể tạo presigned download URL: %s", key)
            raise StorageError(
                StorageMessage.PRESIGNED_DOWNLOAD_URL_FAILED.value
            ) from exc

    async def generate_presigned_download_urls(
        self,
        keys: list[str],
        expires_in: int = 3600,
    ) -> dict[str, str]:
        if not keys:
            return {}

        try:
            async with self._get_s3_client() as s3:
                urls: dict[str, str] = {}
                for key in dict.fromkeys(keys):
                    urls[key] = await s3.generate_presigned_url(
                        ClientMethod="get_object",
                        Params={"Bucket": settings.s3_bucket_name, "Key": key},
                        ExpiresIn=expires_in,
                    )
                return urls
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể tạo presigned download URLs")
            raise StorageError(
                StorageMessage.PRESIGNED_DOWNLOAD_URL_FAILED.value
            ) from exc

    async def delete_file(self, key: str) -> None:
        try:
            async with self._get_s3_client() as s3:
                await s3.delete_object(
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                )
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể xóa object: %s", key)
            raise StorageError(StorageMessage.DELETE_FAILED.value) from exc

    async def delete_files_batch(self, keys: list[str]) -> list[str]:
        if not keys:
            return []

        failed_keys: list[str] = []

        try:
            async with self._get_s3_client() as s3:
                for start in range(0, len(keys), DELETE_BATCH_SIZE):
                    batch_keys = keys[start : start + DELETE_BATCH_SIZE]
                    response = await s3.delete_objects(
                        Bucket=settings.s3_bucket_name,
                        Delete={
                            "Objects": [{"Key": key} for key in batch_keys],
                            "Quiet": True,
                        },
                    )
                    failed_keys.extend(
                        error["Key"] for error in response.get("Errors", [])
                    )
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể xóa hàng loạt objects")
            raise StorageError(StorageMessage.DELETE_BATCH_FAILED.value) from exc

        if failed_keys:
            logger.warning("Một số object xóa thất bại: %s", failed_keys)

        return failed_keys

    async def list_files(self, prefix: str = "") -> list[StorageFile]:
        results: list[StorageFile] = []

        try:
            async with self._get_s3_client() as s3:
                paginator = s3.get_paginator("list_objects_v2")
                async for page in paginator.paginate(
                    Bucket=settings.s3_bucket_name,
                    Prefix=prefix,
                ):
                    for item in page.get("Contents", []):
                        results.append(
                            {
                                "key": item["Key"],
                                "size": item["Size"],
                                "last_modified": item["LastModified"],
                                "etag": item["ETag"].strip('"'),
                            }
                        )
            return results
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Không thể liệt kê objects với prefix: %s", prefix)
            raise StorageError(StorageMessage.LIST_FAILED.value) from exc

    async def get_file_size(self, key: str) -> int | None:
        try:
            async with self._get_s3_client() as s3:
                response = await s3.head_object(
                    Bucket=settings.s3_bucket_name,
                    Key=key,
                )
            return response["ContentLength"]
        except ClientError as exc:
            if self._is_not_found_error(exc):
                return None

            logger.exception("Không thể lấy dung lượng object: %s", key)
            raise StorageError(StorageMessage.FILE_EXISTS_CHECK_FAILED.value) from exc
        except BotoCoreError as exc:
            logger.exception("Không thể lấy dung lượng object: %s", key)
            raise StorageError(StorageMessage.FILE_EXISTS_CHECK_FAILED.value) from exc

    async def file_exists(self, key: str) -> bool:
        return await self.get_file_size(key) is not None
