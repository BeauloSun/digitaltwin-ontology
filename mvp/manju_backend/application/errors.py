"""Stable application errors for inbound adapters.

These errors describe business outcomes without carrying an HTTP status code or
database exception. The authoritative HTTP API and trusted internal adapters may
map the same error vocabulary to their own transport semantics.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, ClassVar


class ApplicationError(Exception):
    """Base class for expected, safe-to-report application failures."""

    code: ClassVar[str] = "application_error"

    def __init__(
        self,
        message: str,
        *,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = MappingProxyType(dict(details or {}))


class ApplicationValidationError(ApplicationError):
    code = "invalid_request"


class ResourceNotFoundError(ApplicationError):
    code = "resource_not_found"

    def __init__(self, resource_id: str, *, kind: str = "Resource") -> None:
        super().__init__(
            f"{kind} was not found.",
            details={"resource_id": resource_id, "kind": kind},
        )


class ResourceAlreadyExistsError(ApplicationError):
    code = "resource_already_exists"

    def __init__(self, resource_id: str) -> None:
        super().__init__(
            "A Resource with this identity already exists.",
            details={"resource_id": resource_id},
        )


class ConnectionTypeNameConflictError(ApplicationError):
    code = "connection_type_name_conflict"

    def __init__(self, name: str, existing_resource_id: str) -> None:
        super().__init__(
            "A ConnectionType with this name already exists.",
            details={"name": name, "existing_resource_id": existing_resource_id},
        )


class VersionConflictError(ApplicationError):
    code = "version_conflict"

    def __init__(self, resource_id: str, current_source_version: int | None) -> None:
        details: dict[str, Any] = {"resource_id": resource_id}
        if current_source_version is not None:
            details["current_source_version"] = current_source_version
        super().__init__(
            "The Resource was modified by another request.",
            details=details,
        )


class ViewBindingVersionConflictError(ApplicationError):
    code = "version_conflict"

    def __init__(
        self,
        target_resource_id: str,
        surface: str,
        current_binding_version: int | None,
    ) -> None:
        details: dict[str, Any] = {
            "target_resource_id": target_resource_id,
            "surface": surface,
        }
        if current_binding_version is not None:
            details["current_binding_version"] = current_binding_version
        super().__init__("The View Binding was modified by another request.", details=details)


class InvalidPropertiesError(ApplicationValidationError):
    code = "invalid_properties"

    def __init__(
        self,
        message: str,
        *,
        property_keys: tuple[str, ...] = (),
    ) -> None:
        details: dict[str, Any] = {}
        if property_keys:
            details["property_keys"] = property_keys
        super().__init__(message, details=details)


class InvalidReferenceError(ApplicationValidationError):
    code = "invalid_reference"


class ApplicationInvariantError(RuntimeError):
    """Authoritative records disagree; inbound adapters must not expose details."""
