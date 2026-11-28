"""JWT cookie and explicit CSRF helpers for the authentication endpoints.

DRF APIViews are CSRF-exempt at the middleware level. Therefore a valid
``csrftoken`` cookie plus ``X-CSRFToken`` header must be checked explicitly in
refresh and logout; relying only on ``CsrfViewMiddleware`` is not sufficient.
"""

from django.conf import settings
from django.middleware.csrf import get_token, rotate_token
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import PermissionDenied

_EPOCH = "Thu, 01 Jan 1970 00:00:00 GMT"


def access_token_expires_in() -> int:
    """Return the configured access-token lifetime in whole seconds."""
    lifetime = settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"]
    if hasattr(lifetime, "total_seconds"):
        return int(lifetime.total_seconds())
    return int(lifetime)


def set_refresh_cookie(response, refresh_token) -> None:
    """Write the refresh JWT as an HttpOnly cookie, never into the JSON body."""
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        str(refresh_token),
        max_age=settings.REFRESH_COOKIE_MAX_AGE,
        path=settings.REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=settings.REFRESH_COOKIE_HTTPONLY,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def clear_refresh_cookie(response) -> None:
    """Expire the refresh cookie with matching path and security attributes."""
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        "",
        max_age=0,
        expires=_EPOCH,
        path=settings.REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=settings.REFRESH_COOKIE_HTTPONLY,
        samesite=settings.REFRESH_COOKIE_SAMESITE,
    )


def set_csrf_cookie(request, response) -> str:
    """Ensure a readable CSRF cookie is present on the response."""
    token = get_token(request)
    response.set_cookie(
        settings.CSRF_COOKIE_NAME,
        token,
        max_age=settings.CSRF_COOKIE_AGE,
        path=settings.CSRF_COOKIE_PATH or "/",
        domain=settings.CSRF_COOKIE_DOMAIN,
        secure=settings.CSRF_COOKIE_SECURE,
        httponly=settings.CSRF_COOKIE_HTTPONLY,
        samesite=settings.CSRF_COOKIE_SAMESITE,
    )
    return token


def renew_csrf_cookie(request, response) -> str:
    """Rotate and write the CSRF cookie (used by GET /auth/csrf/)."""
    rotate_token(request)
    return set_csrf_cookie(request, response)


def enforce_csrf(request) -> None:
    """Run Django's CSRF validation explicitly for refresh/logout.

    ``request`` is the DRF request; the middleware helper needs the underlying
    Django/WSGI request so the cookie and header are read from the same object.
    """
    django_request = getattr(request, "_request", request)
    check = CSRFCheck(lambda req: None)
    check.process_request(django_request)
    reason = check.process_view(django_request, None, (), {})
    if reason:
        raise PermissionDenied(
            "La verificación CSRF falló.",
            code="csrf_failed",
        )
