"""File-management endpoints."""

from __future__ import annotations

import io

from fastapi import APIRouter, HTTPException, Request, UploadFile, File
from fastapi.responses import StreamingResponse

from ..engine import transforms as T

router = APIRouter(prefix="/api/files", tags=["files"])


def _store(request: Request):
    return request.app.state.file_store


@router.post("/upload")
async def upload_file(request: Request, file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(400, detail={"error": "Missing filename"})
    data = await file.read()
    try:
        meta = await _store(request).upload(file.filename, data)
    except Exception as exc:
        raise HTTPException(400, detail={"error": "Failed to load file", "detail": str(exc)})
    df = await _store(request).load_df(meta["file_id"])
    return {
        "file": meta,
        "preview": T.preview_rows(df, limit=100),
        "schema": T.schema_summary(df),
    }


@router.get("")
async def list_files(request: Request):
    return {"files": await _store(request).list()}


@router.get("/{file_id}/preview")
async def preview(request: Request, file_id: str, limit: int = 100, offset: int = 0):
    try:
        df = await _store(request).load_df(file_id)
    except KeyError:
        raise HTTPException(404, detail={"error": "File not found"})
    return {
        "file_id": file_id,
        "row_count": df.height,
        "column_count": df.width,
        "rows": T.preview_rows(df, limit=limit, offset=offset),
        "schema": T.schema_summary(df),
    }


@router.get("/{file_id}/schema")
async def schema(request: Request, file_id: str):
    try:
        df = await _store(request).load_df(file_id)
    except KeyError:
        raise HTTPException(404, detail={"error": "File not found"})
    return {"file_id": file_id, "schema": T.schema_summary(df)}


@router.delete("/{file_id}")
async def delete_file(request: Request, file_id: str):
    ok = await _store(request).delete(file_id)
    if not ok:
        raise HTTPException(404, detail={"error": "File not found"})
    return {"deleted": file_id}


@router.get("/{file_id}/download")
async def download(request: Request, file_id: str, fmt: str = "csv"):
    try:
        df = await _store(request).load_df(file_id)
        meta = await _store(request).get_meta(file_id)
    except KeyError:
        raise HTTPException(404, detail={"error": "File not found"})

    buf = io.BytesIO()
    if fmt == "csv":
        df.write_csv(buf)
        media = "text/csv"
        ext = "csv"
    elif fmt == "parquet":
        df.write_parquet(buf)
        media = "application/octet-stream"
        ext = "parquet"
    elif fmt == "json":
        df.write_json(buf)
        media = "application/json"
        ext = "json"
    else:
        raise HTTPException(400, detail={"error": f"Unsupported format: {fmt}"})

    buf.seek(0)
    name = meta.get("original_name", file_id).rsplit(".", 1)[0] + f".{ext}"
    return StreamingResponse(
        buf,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
