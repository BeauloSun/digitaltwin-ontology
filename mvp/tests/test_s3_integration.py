from __future__ import annotations

import asyncio
import io
import os
import uuid

import pytest

from manju_backend.ports.object_store import ObjectNotFound, ObjectWrite
from manju_database.config import S3Settings
from manju_database.s3 import S3ObjectStore, S3Runtime

pytestmark = pytest.mark.skipif(
    os.environ.get("MANJU_S3_INTEGRATION") != "1",
    reason="set MANJU_S3_INTEGRATION=1 to run against an isolated object prefix",
)


def test_s3_object_adapter_real_round_trip() -> None:
    asyncio.run(_exercise_real_object_adapter())


async def _exercise_real_object_adapter() -> None:
    key = f"_integration/{uuid.uuid4()}/payload.bin"
    payload = b"manju-s3-integration"
    settings = S3Settings(
        connection_name="integration",
        endpoint_url=os.environ["MANJU_S3_ENDPOINT_URL"],
        bucket=os.environ["MANJU_S3_BUCKET"],
        region=os.environ.get("MANJU_S3_REGION") or None,
        access_key_id=os.environ["MANJU_S3_ACCESS_KEY_ID"],
        secret_access_key=os.environ["MANJU_S3_SECRET_ACCESS_KEY"],
        session_token=os.environ.get("MANJU_S3_SESSION_TOKEN") or None,
    )

    async with S3Runtime(settings) as runtime:
        store = S3ObjectStore(runtime)
        try:
            written = await store.put(
                ObjectWrite(
                    key=key,
                    content_length=len(payload),
                    content_type="application/octet-stream",
                ),
                io.BytesIO(payload),
            )
            inspected = await store.stat(key)
            destination = io.BytesIO()
            downloaded = await store.download(key, destination)

            assert written.key == key
            assert inspected is not None
            assert inspected.content_length == len(payload)
            assert downloaded.etag == inspected.etag
            assert destination.getvalue() == payload
        finally:
            await store.remove(key)

        assert await store.stat(key) is None
        await store.remove(key)
        with pytest.raises(ObjectNotFound):
            await store.download(key, io.BytesIO())
