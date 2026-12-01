"""Permissions for the business endpoints.

Every business endpoint requires an authenticated, active, non-anonymized user;
ownership is enforced by scoping querysets (see ``OwnedQuerysetMixin``).
"""

from rest_framework.permissions import IsAuthenticated


class IsActiveAccount(IsAuthenticated):
    def has_permission(self, request, view):
        user = request.user
        return bool(
            super().has_permission(request, view)
            and user.is_active
            and user.anonymized_at is None
        )
