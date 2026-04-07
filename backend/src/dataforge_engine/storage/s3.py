"""AWS S3 storage backend (stub)."""

from __future__ import annotations

from typing import BinaryIO

from .base import StorageBackend


class S3Storage(StorageBackend):
    """AWS S3 storage backend.

    Configuration:
        bucket_name: str
        prefix: str = "dataforge/"
        region: str = "us-east-1"

    Requires: boto3, AWS credentials configured.

    TODO:
        - Implement save() using s3.put_object()
        - Implement load() using s3.get_object()
        - Implement delete() using s3.delete_object()
        - Implement list_files() using s3.list_objects_v2()
        - Add multipart upload for large files
        - Add presigned URL generation for direct browser uploads
    """

    def __init__(
        self,
        bucket_name: str,
        prefix: str = "dataforge/",
        region: str = "us-east-1",
    ) -> None:
        self.bucket_name = bucket_name
        self.prefix = prefix.rstrip("/") + "/"
        self.region = region
        # import boto3
        # self.client = boto3.client("s3", region_name=region)

    def _key(self, key: str) -> str:
        return f"{self.prefix}{key}"

    async def save(self, key: str, data: BinaryIO) -> str:
        raise NotImplementedError(
            "S3Storage.save not implemented. Install boto3 and call "
            "self.client.put_object(Bucket=self.bucket_name, Key=self._key(key), Body=data)."
        )

    async def load(self, key: str) -> bytes:
        raise NotImplementedError(
            "S3Storage.load not implemented. Use self.client.get_object(...)['Body'].read()."
        )

    async def delete(self, key: str) -> bool:
        raise NotImplementedError(
            "S3Storage.delete not implemented. Use self.client.delete_object(...)."
        )

    async def list_files(self) -> list[dict]:
        raise NotImplementedError(
            "S3Storage.list_files not implemented. Use s3.list_objects_v2 with Prefix=self.prefix."
        )

    async def exists(self, key: str) -> bool:
        raise NotImplementedError(
            "S3Storage.exists not implemented. Use head_object and catch ClientError 404."
        )

    def local_path(self, key: str) -> str | None:
        # Remote backend: no local path. Callers should use load() to fetch bytes.
        return None
