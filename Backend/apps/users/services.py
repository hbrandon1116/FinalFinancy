"""User domain services.

These services own authentication token lifecycle and account state changes.
Views remain responsible for HTTP cookies and serialization; token and account
transitions stay here so they can be reused by tests and future endpoints.
"""

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import update_last_login
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken, TokenError

from apps.common.exceptions import DuplicateResource

User = get_user_model()


def _invalid_token() -> AuthenticationFailed:
    return AuthenticationFailed(
        "El token no es válido o ha expirado.",
        code="invalid_token",
    )


def authenticate_user(email, password, request=None):
    """Authenticate an email/password pair and update last login on success.

    Django's ModelBackend already performs a dummy password hash for unknown
    users and returns ``None`` for inactive accounts. The explicit checks keep
    the same generic response if a future backend behaves differently.
    """
    normalized_email = User.objects.normalize_email(email)
    user = authenticate(
        request=request,
        username=normalized_email,
        password=password,
    )
    if (
        user is None
        or not user.is_active
        or user.anonymized_at is not None
    ):
        raise AuthenticationFailed(
            "Credenciales inválidas.",
            code="invalid_credentials",
        )

    if api_settings.UPDATE_LAST_LOGIN:
        update_last_login(None, user)
    return user


def create_token_pair(user):
    """Create a refresh token and its access token for a user."""
    refresh = RefreshToken.for_user(user)
    return refresh, refresh.access_token


def rotate_refresh_token(raw_token):
    """Validate and rotate a refresh token, returning (user, access, refresh).

    The previous token is blacklisted before the refresh claims are renewed.
    The new refresh token is inserted into the outstanding-token table so it can
    later be rotated or revoked in the same way.
    """
    if not raw_token:
        raise _invalid_token()

    try:
        refresh = RefreshToken(raw_token)
    except TokenError as exc:
        raise _invalid_token() from exc

    user_id = refresh.payload.get(api_settings.USER_ID_CLAIM)
    if user_id is None:
        raise _invalid_token()

    try:
        user = User.objects.get(
            **{api_settings.USER_ID_FIELD: user_id}
        )
    except (
        User.DoesNotExist,
        DjangoValidationError,
        TypeError,
        ValueError,
    ) as exc:
        raise _invalid_token() from exc

    if not user.is_active or user.anonymized_at is not None:
        raise _invalid_token()

    access = refresh.access_token

    with transaction.atomic():
        if api_settings.BLACKLIST_AFTER_ROTATION:
            try:
                refresh.blacklist()
            except AttributeError:
                # The blacklist app is required in this project; tolerate the
                # missing method only so the service remains testable in a
                # stripped-down SimpleJWT configuration.
                pass

        refresh.set_jti()
        refresh.set_exp()
        refresh.set_iat()
        refresh.outstand()

    return user, access, refresh


def revoke_refresh_token(raw_token):
    """Blacklist one refresh token. Invalid or expired tokens are rejected."""
    if not raw_token:
        raise _invalid_token()

    try:
        refresh = RefreshToken(raw_token)
        refresh.blacklist()
    except TokenError as exc:
        raise _invalid_token() from exc


def revoke_all_refresh_tokens(user):
    """Blacklist every outstanding refresh token for an account."""
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


def change_password(user, new_password):
    """Set a new password and revoke refresh tokens in one transaction."""
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        revoke_all_refresh_tokens(user)


def deactivate_account(user):
    """Deactivate an account without deleting its financial history."""
    with transaction.atomic():
        now = timezone.now()
        user.is_active = False
        user.deactivated_at = now
        user.save(
            update_fields=[
                "is_active",
                "deactivated_at",
                "updated_at",
            ]
        )
        revoke_all_refresh_tokens(user)


def anonymize_account(user):
    """Anonymize identity while preserving the User row and its ownership."""
    with transaction.atomic():
        now = timezone.now()
        user.email = f"deleted-{user.pk}@example.invalid"
        user.full_name = "Usuario eliminado"
        user.is_active = False
        user.deactivated_at = now
        user.anonymized_at = now
        user.save(
            update_fields=[
                "email",
                "full_name",
                "is_active",
                "deactivated_at",
                "anonymized_at",
                "updated_at",
            ]
        )
        revoke_all_refresh_tokens(user)


def register_user(*, full_name, email, password):
    """Create the account, record the terms and seed default categories.

    Everything happens in one transaction: if any step fails no account is
    created (api-contract.md §4.1). ``terms_accepted_at`` is always set by the
    server.
    """
    # Imported here to keep ``users`` importable before ``categories`` is ready.
    from apps.categories.services import create_default_categories

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                email=email,
                password=password,
                full_name=full_name,
                terms_accepted_at=timezone.now(),
            )
            create_default_categories(user)
    except IntegrityError as exc:
        raise DuplicateResource(
            "Ya existe una cuenta con ese correo electrónico."
        ) from exc
    return user
