from __future__ import annotations

import asyncio
import logging
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from ..config import Settings
from ..errors import ArtifactError

logger = logging.getLogger(__name__)


class ArtifactStore:
    """Writes task artifacts to MinIO under a user/task-scoped key prefix."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.bucket = settings.minio_bucket_exports
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.minio_endpoint,
            aws_access_key_id=settings.minio_access_key,
            aws_secret_access_key=settings.minio_secret_key,
            region_name="us-east-1",
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        self._bucket_ready = False

    async def upload_text(self, object_key: str, content: str, content_type: str) -> None:
        try:
            await asyncio.to_thread(self._upload_text_sync, object_key, content, content_type)
        except ArtifactError:
            raise
        except Exception as exc:
            logger.warning("MinIO upload failed: %s", exc.__class__.__name__)
            raise ArtifactError() from exc

    def _upload_text_sync(self, object_key: str, content: str, content_type: str) -> None:
        self._ensure_bucket_sync()
        self.client.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=content.encode("utf-8"),
            ContentType=content_type,
        )

    def _ensure_bucket_sync(self) -> None:
        if self._bucket_ready:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchBucket", "NotFound"} or status == 404:
                try:
                    self.client.create_bucket(Bucket=self.bucket)
                except ClientError as create_exc:
                    create_code = str(create_exc.response.get("Error", {}).get("Code", ""))
                    if create_code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                        raise
            else:
                raise
        self._bucket_ready = True

    @staticmethod
    def content_type_for(kind: str) -> str:
        if kind == "review_md":
            return "text/markdown; charset=utf-8"
        if kind == "result_json":
            return "application/json; charset=utf-8"
        return "application/octet-stream"
