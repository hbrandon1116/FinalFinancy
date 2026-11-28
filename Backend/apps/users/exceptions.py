"""User-domain exceptions used by the authentication endpoints.

The centralized DRF exception handler preserves declared contract codes such as
``reauth_failed``. Keeping this exception here avoids returning a generic
``validation_error`` when the current password is wrong.
"""

from rest_framework import exceptions, status


class ReauthenticationFailed(exceptions.APIException):
    """The current password supplied by an authenticated user is incorrect."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La contraseña actual no coincide."
    default_code = "reauth_failed"


class DuplicateResource(exceptions.APIException):
    """A unique user attribute already exists."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Ya existe un recurso con esos datos."
    default_code = "duplicate_resource"
