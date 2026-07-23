"""S3-compatible object adapter backed by the official MinIO Python SDK."""

from .object_store import S3ObjectStore
from .runtime import S3Health, S3Runtime

__all__ = [
    "S3Health",
    "S3ObjectStore",
    "S3Runtime",
]
