import asyncio
import logging
from pathlib import Path

from botocore.client import BaseClient
from botocore.exceptions import BotoCoreError, ClientError

from src.core.exceptions import StorageError

logger = logging.getLogger("storage_service")


class R2StorageService:
    def __init__(self, client: BaseClient, bucket: str) -> None:
        self.client = client
        self.bucket = bucket

    async def upload(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None:
        extra_args = {"CacheControl": cache_control} if cache_control else {}
        try:
            await asyncio.to_thread(
                self.client.put_object,
                Bucket=self.bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                **extra_args,
            )
        except (ClientError, BotoCoreError) as error:
            logger.exception("[STORAGE] Failed to upload %s", key)
            raise StorageError(f"Could not upload {key}") from error

        logger.info("[STORAGE] Uploaded %s (%d bytes, %s)", key, len(data), content_type)

    async def delete(self, key: str) -> None:
        try:
            await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)
        except (ClientError, BotoCoreError) as error:
            logger.exception("[STORAGE] Failed to delete %s", key)
            raise StorageError(f"Could not delete {key}") from error

        logger.info("[STORAGE] Deleted %s", key)


class LocalStorageService:
    """Development fallback when Cloudflare R2 is not configured.

    Writes uploads to a local directory instead of R2 so the app
    can run locally without any CF_* credentials.
    """

    def __init__(self, base_dir: str = ".local_uploads") -> None:
        self.base_dir = Path(base_dir)

    async def upload(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str | None = None,
    ) -> None:
        path = self.base_dir / key
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)
        logger.warning(
            "[STORAGE] R2 not configured, saved %s to local storage (%d bytes, %s)",
            key,
            len(data),
            content_type,
        )

    async def delete(self, key: str) -> None:
        path = self.base_dir / key
        await asyncio.to_thread(path.unlink, missing_ok=True)
        logger.warning("[STORAGE] R2 not configured, deleted local file %s", key)
