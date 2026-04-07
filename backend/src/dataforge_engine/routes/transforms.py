"""Transformation endpoints. All transforms operate on a stored file_id."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ..engine import transforms as T

router = APIRouter(prefix="/api/transform", tags=["transforms"])


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------
class FileTarget(BaseModel):
    file_id: str


class FillNullsRequest(FileTarget):
    column: str
    strategy: Literal["mean", "median", "mode", "constant", "forward", "backward"]
    constant: Any | None = None


class RemoveDuplicatesRequest(FileTarget):
    subset: list[str] | None = None


class DropColumnsRequest(FileTarget):
    columns: list[str]


class RenameColumnsRequest(FileTarget):
    mapping: dict[str, str]


class CastTypesRequest(FileTarget):
    casts: dict[str, Literal["string", "int", "float", "date", "datetime", "bool"]]


class FilterRowsRequest(FileTarget):
    column: str
    op: Literal["eq", "ne", "contains", "gt", "lt", "gte", "lte", "is_null", "is_not_null"]
    value: Any | None = None


class SortRequest(FileTarget):
    by: list[str]
    descending: list[bool] | bool = False


class AddColumnRequest(FileTarget):
    name: str
    expression: str


class TrimWhitespaceRequest(FileTarget):
    columns: list[str] | None = None


class StandardizeCaseRequest(FileTarget):
    columns: list[str]
    style: Literal["upper", "lower", "title"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _store(request: Request):
    return request.app.state.file_store


async def _apply(request: Request, file_id: str, fn, *args, **kwargs):
    try:
        df = await _store(request).load_df(file_id)
    except KeyError:
        raise HTTPException(404, detail={"error": "File not found"})
    rows_before = df.height
    cols_before = df.columns
    try:
        new_df = fn(df, *args, **kwargs)
    except ValueError as exc:
        raise HTTPException(400, detail={"error": "Bad transform", "detail": str(exc)})
    except Exception as exc:
        raise HTTPException(500, detail={"error": "Transform failed", "detail": str(exc)})
    meta = await _store(request).save_df(file_id, new_df)
    return {
        "file": meta,
        "preview": T.preview_rows(new_df, limit=100),
        "schema": T.schema_summary(new_df),
        "stats": {
            "rows_before": rows_before,
            "rows_after": new_df.height,
            "columns_before": cols_before,
            "columns_after": new_df.columns,
        },
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("/fill-nulls")
async def fill_nulls(request: Request, body: FillNullsRequest):
    return await _apply(
        request, body.file_id, T.fill_nulls, body.column, body.strategy, body.constant
    )


@router.post("/remove-duplicates")
async def remove_duplicates(request: Request, body: RemoveDuplicatesRequest):
    return await _apply(request, body.file_id, T.remove_duplicates, body.subset)


@router.post("/drop-columns")
async def drop_columns(request: Request, body: DropColumnsRequest):
    return await _apply(request, body.file_id, T.drop_columns, body.columns)


@router.post("/rename-columns")
async def rename_columns(request: Request, body: RenameColumnsRequest):
    return await _apply(request, body.file_id, T.rename_columns, body.mapping)


@router.post("/cast-types")
async def cast_types(request: Request, body: CastTypesRequest):
    return await _apply(request, body.file_id, T.cast_types, body.casts)


@router.post("/filter-rows")
async def filter_rows(request: Request, body: FilterRowsRequest):
    return await _apply(request, body.file_id, T.filter_rows, body.column, body.op, body.value)


@router.post("/sort")
async def sort_rows(request: Request, body: SortRequest):
    return await _apply(request, body.file_id, T.sort, body.by, body.descending)


@router.post("/add-column")
async def add_column(request: Request, body: AddColumnRequest):
    return await _apply(request, body.file_id, T.add_column, body.name, body.expression)


@router.post("/trim-whitespace")
async def trim_whitespace(request: Request, body: TrimWhitespaceRequest):
    return await _apply(request, body.file_id, T.trim_whitespace, body.columns)


@router.post("/standardize-case")
async def standardize_case(request: Request, body: StandardizeCaseRequest):
    return await _apply(request, body.file_id, T.standardize_case, body.columns, body.style)
