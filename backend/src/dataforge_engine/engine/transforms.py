"""Pure Polars transformations.

Each function takes a ``polars.DataFrame`` plus parameters and returns a new
``polars.DataFrame``. No I/O, no globals.
"""

from __future__ import annotations

from typing import Any, Iterable, Literal

import polars as pl


FillStrategy = Literal["mean", "median", "mode", "constant", "forward", "backward"]
CastTarget = Literal["string", "int", "float", "date", "datetime", "bool"]
FilterOp = Literal["eq", "ne", "contains", "gt", "lt", "gte", "lte", "is_null", "is_not_null"]
CaseStyle = Literal["upper", "lower", "title"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ensure_columns(df: pl.DataFrame, columns: Iterable[str]) -> None:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"Columns not found in dataframe: {missing}")


def _cast_dtype(target: CastTarget) -> pl.DataType:
    mapping: dict[str, pl.DataType] = {
        "string": pl.String,
        "int": pl.Int64,
        "float": pl.Float64,
        "date": pl.Date,
        "datetime": pl.Datetime,
        "bool": pl.Boolean,
    }
    if target not in mapping:
        raise ValueError(f"Unsupported cast target: {target}")
    return mapping[target]


# ---------------------------------------------------------------------------
# Transforms
# ---------------------------------------------------------------------------
def fill_nulls(
    df: pl.DataFrame,
    column: str,
    strategy: FillStrategy,
    constant: Any | None = None,
) -> pl.DataFrame:
    """Fill nulls in ``column`` using ``strategy``."""
    _ensure_columns(df, [column])
    col = pl.col(column)

    if strategy == "constant":
        if constant is None:
            raise ValueError("strategy='constant' requires a `constant` value")
        return df.with_columns(col.fill_null(constant))
    if strategy == "mean":
        value = df[column].mean()
        return df.with_columns(col.fill_null(value))
    if strategy == "median":
        value = df[column].median()
        return df.with_columns(col.fill_null(value))
    if strategy == "mode":
        modes = df[column].drop_nulls().mode()
        if modes.len() == 0:
            return df
        return df.with_columns(col.fill_null(modes[0]))
    if strategy == "forward":
        return df.with_columns(col.fill_null(strategy="forward"))
    if strategy == "backward":
        return df.with_columns(col.fill_null(strategy="backward"))
    raise ValueError(f"Unknown strategy: {strategy}")


def remove_duplicates(df: pl.DataFrame, subset: list[str] | None = None) -> pl.DataFrame:
    """Drop duplicate rows; optionally restrict to a column subset."""
    if subset:
        _ensure_columns(df, subset)
    return df.unique(subset=subset, keep="first", maintain_order=True)


def drop_columns(df: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    _ensure_columns(df, columns)
    return df.drop(columns)


def rename_columns(df: pl.DataFrame, mapping: dict[str, str]) -> pl.DataFrame:
    _ensure_columns(df, list(mapping.keys()))
    return df.rename(mapping)


def cast_types(df: pl.DataFrame, casts: dict[str, CastTarget]) -> pl.DataFrame:
    """Cast each ``column -> target_type``."""
    _ensure_columns(df, list(casts.keys()))
    exprs = [pl.col(c).cast(_cast_dtype(t), strict=False) for c, t in casts.items()]
    return df.with_columns(exprs)


def filter_rows(
    df: pl.DataFrame,
    column: str,
    op: FilterOp,
    value: Any | None = None,
) -> pl.DataFrame:
    """Filter rows in ``df`` by a single condition."""
    _ensure_columns(df, [column])
    col = pl.col(column)

    if op == "eq":
        expr = col == value
    elif op == "ne":
        expr = col != value
    elif op == "contains":
        expr = col.cast(pl.String).str.contains(str(value), literal=True)
    elif op == "gt":
        expr = col > value
    elif op == "lt":
        expr = col < value
    elif op == "gte":
        expr = col >= value
    elif op == "lte":
        expr = col <= value
    elif op == "is_null":
        expr = col.is_null()
    elif op == "is_not_null":
        expr = col.is_not_null()
    else:
        raise ValueError(f"Unknown filter op: {op}")
    return df.filter(expr)


def sort(df: pl.DataFrame, by: list[str], descending: list[bool] | bool = False) -> pl.DataFrame:
    _ensure_columns(df, by)
    return df.sort(by=by, descending=descending)


def add_column(df: pl.DataFrame, name: str, expression: str) -> pl.DataFrame:
    """Add a computed column.

    The ``expression`` is a small DSL: a Python expression evaluated against
    the polars expression namespace, with column references like ``col('A')``
    and ``pl.col('A')`` available. Use sparingly — for an MVP we accept the
    risk; a production version should use a proper parser.
    """
    safe_globals = {"pl": pl, "col": pl.col}
    try:
        expr = eval(expression, safe_globals, {})  # noqa: S307 - intentional MVP
    except Exception as exc:
        raise ValueError(f"Invalid expression: {exc}") from exc
    if not isinstance(expr, pl.Expr):
        expr = pl.lit(expr)
    return df.with_columns(expr.alias(name))


def trim_whitespace(df: pl.DataFrame, columns: list[str] | None = None) -> pl.DataFrame:
    """Trim whitespace on string columns. If ``columns`` is None, trims all string columns."""
    if columns is None:
        columns = [c for c, dt in zip(df.columns, df.dtypes) if dt == pl.String]
    else:
        _ensure_columns(df, columns)
    return df.with_columns([pl.col(c).cast(pl.String).str.strip_chars() for c in columns])


def standardize_case(
    df: pl.DataFrame,
    columns: list[str],
    style: CaseStyle,
) -> pl.DataFrame:
    _ensure_columns(df, columns)
    if style == "upper":
        exprs = [pl.col(c).cast(pl.String).str.to_uppercase() for c in columns]
    elif style == "lower":
        exprs = [pl.col(c).cast(pl.String).str.to_lowercase() for c in columns]
    elif style == "title":
        exprs = [pl.col(c).cast(pl.String).str.to_titlecase() for c in columns]
    else:
        raise ValueError(f"Unknown case style: {style}")
    return df.with_columns(exprs)


# ---------------------------------------------------------------------------
# Schema / preview helpers (used by routes)
# ---------------------------------------------------------------------------
def schema_summary(df: pl.DataFrame) -> list[dict]:
    """Return per-column metadata: name, dtype, null_count, n_unique, sample."""
    summaries: list[dict] = []
    for col in df.columns:
        s = df[col]
        try:
            n_unique = int(s.n_unique())
        except Exception:
            n_unique = None
        sample_vals = s.drop_nulls().head(5).to_list()
        summaries.append(
            {
                "name": col,
                "dtype": str(s.dtype),
                "null_count": int(s.null_count()),
                "n_unique": n_unique,
                "sample": [_jsonify(v) for v in sample_vals],
            }
        )
    return summaries


def preview_rows(df: pl.DataFrame, limit: int = 100, offset: int = 0) -> list[dict]:
    """Return up to ``limit`` rows starting at ``offset`` as JSON-safe dicts."""
    sliced = df.slice(offset, limit)
    return [{k: _jsonify(v) for k, v in row.items()} for row in sliced.iter_rows(named=True)]


def _jsonify(value: Any) -> Any:
    """Convert polars/python types to JSON-safe primitives."""
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
