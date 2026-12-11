from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    """Administrative access for subscription management.

    NOTE: D-03 is pending (superuser-only vs is_staff). Current implementation
    requires is_staff; can be tightened when D-03 is resolved.
    """

    message = 'No tiene permiso para realizar esta acci?n.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.is_staff)
