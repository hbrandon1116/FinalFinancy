"""Custom user model.

The schema follows docs/backend/database-design.md §4.1. This model belongs to
phase 1 (User, base models and initial authentication). Its initial migration is
generated but has not been applied to PostgreSQL; the authentication endpoints
do not create financial tables or apply migrations.
"""

import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MinLengthValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from .managers import UserManager


class User(AbstractUser):
    """Email-based user that owns all financial data."""

    # The product authenticates with email and stores a single full name.
    username = None
    first_name = None
    last_name = None

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Django requires USERNAME_FIELD to be unique. This exact unique index,
    # combined with the lowercase check below, guarantees case-insensitive
    # uniqueness without a second functional unique index.
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(
        max_length=150,
        validators=[MinLengthValidator(2)],
    )
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    anonymized_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "users_user"
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        constraints = [
            models.CheckConstraint(
                condition=Q(email=Lower("email")),
                name="users_user_email_lower_check",
            ),
            models.CheckConstraint(
                # At least two characters after trimming: the first and last
                # characters must be non-whitespace. This also rejects empty,
                # whitespace-only and one-character values.
                condition=Q(full_name__isnull=False)
                & Q(
                    full_name__regex=(
                        r"^[^[:space:]].*[^[:space:]]$"
                    )
                ),
                name="users_user_full_name_valid",
            ),
            models.CheckConstraint(
                condition=Q(terms_accepted_at__isnull=False) | Q(is_staff=True),
                name="users_user_terms_required",
            ),
            models.CheckConstraint(
                condition=Q(anonymized_at__isnull=True) | Q(is_active=False),
                name="users_user_anonymized_inactive",
            ),
            models.CheckConstraint(
                condition=Q(anonymized_at__isnull=True)
                | Q(deactivated_at__isnull=False),
                name="users_user_anonymized_deactivated",
            ),
        ]

    def __str__(self) -> str:
        return self.email

    @staticmethod
    def _strip_full_name(value):
        return value.strip() if isinstance(value, str) else value

    def clean(self):
        super().clean()
        self.full_name = self._strip_full_name(self.full_name)
        if not isinstance(self.full_name, str) or len(self.full_name) < 2:
            raise ValidationError(
                {
                    "full_name": (
                        "El nombre completo debe tener al menos 2 caracteres."
                    )
                }
            )

    def save(self, *args, **kwargs):
        self.full_name = self._strip_full_name(self.full_name)
        super().save(*args, **kwargs)

    def get_full_name(self) -> str:
        return self.full_name

    def get_short_name(self) -> str:
        return self.full_name.split(maxsplit=1)[0] if self.full_name else ""


class PasswordResetToken(models.Model):
    """One-time password reset / invitation token (stored as hash only)."""

    class Purpose(models.TextChoices):
        INVITATION = "invitation", "Invitación"
        PASSWORD_RESET = "password_reset", "Recuperación de contraseña"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="password_reset_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    invalidated_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_password_reset_tokens",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "users_passwordresettoken"
        verbose_name = "token de restablecimiento"
        verbose_name_plural = "tokens de restablecimiento"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F("created_at")),
                name="users_prt_expiry_after_creation",
            ),
            models.CheckConstraint(
                condition=Q(used_at__isnull=True) | Q(invalidated_at__isnull=True),
                name="users_prt_not_used_and_invalidated",
            ),
            models.CheckConstraint(
                condition=Q(purpose__in=["invitation", "password_reset"]),
                name="users_prt_purpose_valid",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(used_at__isnull=True) & Q(invalidated_at__isnull=True),
                name="users_prt_one_active_per_user",
            ),
            models.CheckConstraint(
                condition=Q(token_hash__regex=r"^[0-9a-f]{64}$"),
                name="users_prt_token_hash_sha256",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"], name="users_prt_user_created_idx"),
            models.Index(fields=["expires_at"], name="users_prt_expires_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.purpose} para {self.user_id}"
