"""Snowflake Lakehouse storage backend (stub)."""

from __future__ import annotations

from typing import BinaryIO

from .base import StorageBackend


class SnowflakeStorage(StorageBackend):
    """Snowflake Lakehouse storage backend.

    Configuration:
        account: str
        warehouse: str
        database: str
        schema: str
        stage: str = "@~"  # user stage by default

    Requires: snowflake-connector-python.

    TODO:
        - Implement save() using PUT to stage
        - Implement load() using GET from stage
        - Implement delete() using REMOVE from stage
        - Implement list_files() using LIST @stage
        - Add support for external stages (S3-backed)
        - Add Iceberg table integration
    """

    def __init__(
        self,
        account: str,
        warehouse: str,
        database: str,
        schema: str,
        user: str | None = None,
        password: str | None = None,
        stage: str = "@~",
    ) -> None:
        self.account = account
        self.warehouse = warehouse
        self.database = database
        self.schema = schema
        self.user = user
        self.password = password
        self.stage = stage
        # import snowflake.connector
        # self.conn = snowflake.connector.connect(
        #     account=account, user=user, password=password,
        #     warehouse=warehouse, database=database, schema=schema,
        # )

    async def save(self, key: str, data: BinaryIO) -> str:
        raise NotImplementedError(
            "SnowflakeStorage.save not implemented. Use PUT file://<path> @stage/<key>."
        )

    async def load(self, key: str) -> bytes:
        raise NotImplementedError(
            "SnowflakeStorage.load not implemented. Use GET @stage/<key> file://<local>."
        )

    async def delete(self, key: str) -> bool:
        raise NotImplementedError(
            "SnowflakeStorage.delete not implemented. Use REMOVE @stage/<key>."
        )

    async def list_files(self) -> list[dict]:
        raise NotImplementedError(
            "SnowflakeStorage.list_files not implemented. Use LIST @stage."
        )

    async def exists(self, key: str) -> bool:
        raise NotImplementedError(
            "SnowflakeStorage.exists not implemented. Filter LIST @stage results by name."
        )

    def local_path(self, key: str) -> str | None:
        return None
