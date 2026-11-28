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
