"""Rate limits for unauthenticated and sensitive authentication endpoints."""

import hashlib

from django.contrib.auth import get_user_model
from rest_framework.throttling import SimpleRateThrottle


class _ScopedIPThrottle(SimpleRateThrottle):
    """Base throttle keyed by the client IP address behind a trusted proxy."""

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class LoginIPRateThrottle(_ScopedIPThrottle):
    """Limit login attempts from one IP address."""

    scope = "auth_login_ip"


class LoginAccountRateThrottle(SimpleRateThrottle):
    """Limit login attempts for one normalized account.

    The cache key stores only a SHA-256 digest of the normalized email, never
    the raw address. Normalization prevents trivial bypasses with case or
    surrounding whitespace and does not reveal whether the account exists.
    """

    scope = "auth_login_account"

    def get_cache_key(self, request, view):
        if not isinstance(getattr(request, "data", None), dict):
            return None

        email = request.data.get("email")
        if not isinstance(email, str) or not email.strip():
            return None

        # Reuse the model manager's normalization so throttling and
        # authentication treat the same address identically.
        User = get_user_model()
        normalized = User.objects.normalize_email(email)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": digest}


class RefreshRateThrottle(_ScopedIPThrottle):
    scope = "auth_refresh"


class LogoutRateThrottle(_ScopedIPThrottle):
    scope = "auth_logout"


class CsrfRateThrottle(_ScopedIPThrottle):
    scope = "auth_csrf"


class RegisterRateThrottle(_ScopedIPThrottle):
    """Limit account creation from one IP address."""

    scope = "auth_register"


# Compatibility alias for code or tests that refer to the IP throttle by its
# previous name.
LoginRateThrottle = LoginIPRateThrottle