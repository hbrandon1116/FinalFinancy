"""Shared helpers for the financial API tests."""

import uuid
from datetime import date

from django.utils import timezone
from rest_framework.test import APIClient

from apps.categories.models import Category
from apps.categories.services import create_default_categories
from apps.users.models import User

PASSWORD = "ClaveSegura123"


def make_user(email="laura@example.com", name="Laura Gómez", defaults=True):
    user = User.objects.create_user(
        email=email,
        password=PASSWORD,
        full_name=name,
        terms_accepted_at=timezone.now(),
    )
    if defaults:
        create_default_categories(user)
    return user


def auth_client(user):
    """APIClient authenticated with a real access token (no shortcuts)."""
    from rest_framework_simplejwt.tokens import RefreshToken

    client = APIClient()
    token = RefreshToken.for_user(user).access_token
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def category(user, name, kind="expense"):
    return Category.objects.get(user=user, name=name, kind=kind)


def idem(key=None):
    """Return ``(headers_kwargs, key)`` for an Idempotency-Key request."""
    key = key or str(uuid.uuid4())
    return {"HTTP_IDEMPOTENCY_KEY": key}, key


def d(year, month, day):
    return date(year, month, day)
