"""FastAPI entry point for the DataForge backend."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .file_store import FileStore
from .routes.files import router as files_router
from .routes.transforms import router as transforms_router
from .storage.local import LocalStorage


def _build_storage():
    backend = os.getenv("DATAFORGE_STORAGE", "local").lower()
    if backend == "local":
        return LocalStorage()
    if backend == "s3":
        from .storage.s3 import S3Storage  # local import keeps boto3 optional

        return S3Storage(
            bucket_name=os.environ["DATAFORGE_S3_BUCKET"],
            prefix=os.getenv("DATAFORGE_S3_PREFIX", "dataforge/"),
            region=os.getenv("DATAFORGE_S3_REGION", "us-east-1"),
        )
    if backend == "snowflake":
        from .storage.snowflake import SnowflakeStorage

        return SnowflakeStorage(
            account=os.environ["SNOWFLAKE_ACCOUNT"],
            warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
            database=os.environ["SNOWFLAKE_DATABASE"],
            schema=os.environ["SNOWFLAKE_SCHEMA"],
            user=os.getenv("SNOWFLAKE_USER"),
            password=os.getenv("SNOWFLAKE_PASSWORD"),
            stage=os.getenv("SNOWFLAKE_STAGE", "@~"),
        )
    raise ValueError(f"Unknown DATAFORGE_STORAGE backend: {backend}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    backend = _build_storage()
    store = FileStore(backend)
    await store.load_index()
    app.state.storage = backend
    app.state.file_store = store
    yield


app = FastAPI(title="DataForge Engine", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://localhost(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(files_router)
app.include_router(transforms_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "dataforge-engine"}


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        body = detail
    else:
        body = {"error": str(detail)}
    return JSONResponse(status_code=exc.status_code, content=body)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": "Validation error", "detail": exc.errors()},
    )


def run() -> None:
    """Console-script entry point: ``dataforge-server``."""
    import uvicorn

    host = os.getenv("DATAFORGE_HOST", "127.0.0.1")
    port = int(os.getenv("DATAFORGE_PORT", "8787"))
    uvicorn.run(
        "dataforge_engine.server:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run()
