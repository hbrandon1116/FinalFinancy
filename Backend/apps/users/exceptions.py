"""User-domain exceptions used by the authentication endpoints.

The centralized DRF exception handler preserves declared contract codes such as
``reauth_failed``. Keeping this exception here avoids returning a generic
``validation_error`` when the current password is wrong.
"""

from rest_framework import exceptions, status

# Re-exported for backwards compatibility: the class now lives in ``common``.
from apps.common.exceptions import DuplicateResource  # noqa: F401


class ReauthenticationFailed(exceptions.APIException):
    """The current password supplied by an authenticated user is incorrect."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La contraseña actual no coincide."
    default_code = "reauth_failed"
