"""Stable Application-error to HTTP mapping for the REST inbound adapter."""

from __future__ import annotations

import logging
from typing import Final

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from manju_backend.api.contracts import ErrorDetail, ErrorResponse
from manju_backend.application import (
    ApplicationError,
    ApplicationValidationError,
    ConnectionTypeNameConflictError,
    InvalidPropertiesError,
    InvalidReferenceError,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
    VersionConflictError,
    ViewBindingVersionConflictError,
)

_LOGGER = logging.getLogger(__name__)

APPLICATION_ERROR_HTTP: Final[dict[type[ApplicationError], int]] = {
    ResourceNotFoundError: 404,
    ResourceAlreadyExistsError: 409,
    ConnectionTypeNameConflictError: 409,
    VersionConflictError: 409,
    ViewBindingVersionConflictError: 409,
    InvalidPropertiesError: 422,
    InvalidReferenceError: 422,
    ApplicationValidationError: 422,
    ApplicationError: 400,
}


async def application_error_handler(_request: Request, error: ApplicationError) -> JSONResponse:
    response = ErrorResponse(
        error=ErrorDetail(
            code=error.code,
            message=error.message,
            details=dict(error.details),
        )
    )
    return JSONResponse(
        status_code=_application_error_status(error),
        content=response.model_dump(mode="json"),
    )


async def request_validation_error_handler(
    _request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    fields = tuple(
        {
            "location": list(item.get("loc", ())),
            "message": str(item.get("msg", "Invalid value")),
            "type": str(item.get("type", "value_error")),
        }
        for item in error.errors()
    )
    response = ErrorResponse(
        error=ErrorDetail(
            code="validation_error",
            message="Request validation failed.",
            details={"fields": fields},
        )
    )
    return JSONResponse(status_code=422, content=response.model_dump(mode="json"))


async def unexpected_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Keep infrastructure and invariant details out of public responses."""

    _LOGGER.error(
        "Unhandled API error for %s %s",
        request.method,
        request.url.path,
        exc_info=(type(error), error, error.__traceback__),
    )

    response = ErrorResponse(
        error=ErrorDetail(
            code="internal_error",
            message="The request could not be completed.",
        )
    )
    return JSONResponse(status_code=500, content=response.model_dump(mode="json"))


def _application_error_status(error: ApplicationError) -> int:
    for error_type in type(error).__mro__:
        status = APPLICATION_ERROR_HTTP.get(error_type)
        if status is not None:
            return status
    raise RuntimeError("unmapped ApplicationError type")
