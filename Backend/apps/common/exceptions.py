"""Domain exceptions shared by the business apps.

Each class declares the contract ``code`` so the centralized exception handler
keeps it (see ``exception_handler.py``) instead of falling back to
``validation_error``.
"""

from rest_framework import exceptions, status


class DuplicateResource(exceptions.APIException):
    """A unique business attribute (category, budget, goal, email) exists."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Ya existe un recurso con esos datos."
    default_code = "duplicate_resource"


class ResourceInUse(exceptions.APIException):
    """The resource is referenced and cannot be deleted."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "El recurso está en uso y no puede eliminarse."
    default_code = "resource_in_use"


class ArchivedGoal(exceptions.APIException):
    """The savings goal is archived: read-only and closed to contributions."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "La meta de ahorro está archivada."
    default_code = "archived_goal"


class IdempotencyKeyRequired(exceptions.APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El header Idempotency-Key es obligatorio."
    default_code = "idempotency_key_required"


class InvalidIdempotencyKey(exceptions.APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El header Idempotency-Key debe ser un UUID válido."
    default_code = "invalid_idempotency_key"


class IdempotencyConflict(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "La clave de idempotencia ya fue utilizada con otros datos."
    default_code = "idempotency_conflict"
