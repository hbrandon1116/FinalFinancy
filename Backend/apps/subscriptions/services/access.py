"""Domain evaluation of financial-access eligibility.

This module does not block HTTP requests. It only evaluates access state so
permissions/views can use it in later phases.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from apps.common import dates

from ..models import Subscription


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    state: str
    reason: str | None
    subscription_status: str | None
    coverage_start: date | None
    coverage_end: date | None
    days_remaining: int
    message: str | None = None

    @property
    def is_active_subscription(self) -> bool:
        return self.allowed and self.state == "active"


def _days_remaining(coverage_end: date | None, today: date) -> int:
    if coverage_end is None:
        return 0
    remaining = (coverage_end - today).days + 1
    return remaining if remaining > 0 else 0


def evaluate_access(user, *, today: date | None = None) -> AccessDecision:
    """Evaluate whether a user may access personal financial features.

    Priority order is intentional: account state, then password/terms gates (when
    available), then subscription state, then coverage.
    """
    today = today or dates.business_today()

    if not getattr(user, "is_active", False) or getattr(user, "anonymized_at", None) is not None:
        return AccessDecision(
            allowed=False,
            state="account_inactive",
            reason="account_inactive",
            subscription_status=None,
            coverage_start=None,
            coverage_end=None,
            days_remaining=0,
            message="Tu cuenta no está activa.",
        )

    if getattr(user, "must_change_password", False):
        return AccessDecision(
            allowed=False,
            state="password_change_required",
            reason="password_change_required",
            subscription_status=None,
            coverage_start=None,
            coverage_end=None,
            days_remaining=0,
            message="Debes cambiar tu contraseña antes de continuar.",
        )

    terms_accepted_at = getattr(user, "terms_accepted_at", None)
    if terms_accepted_at is None and not getattr(user, "is_staff", False):
        return AccessDecision(
            allowed=False,
            state="terms_required",
            reason="terms_required",
            subscription_status=None,
            coverage_start=None,
            coverage_end=None,
            days_remaining=0,
            message="Debes aceptar los términos y condiciones.",
        )

    try:
        subscription = user.subscription
    except Subscription.DoesNotExist:
        subscription = None
    except Exception:
        # RelatedObjectDoesNotExist or missing reverse relation
        subscription = None
    if subscription is None:
        return AccessDecision(
            allowed=False,
            state="subscription_missing",
            reason="subscription_missing",
            subscription_status=None,
            coverage_start=None,
            coverage_end=None,
            days_remaining=0,
            message="No tienes una suscripción registrada.",
        )

    coverage_start = subscription.coverage_start
    coverage_end = subscription.coverage_end
    remaining = _days_remaining(coverage_end, today)

    if subscription.status == Subscription.Status.SUSPENDED or subscription.suspended_at is not None:
        return AccessDecision(
            allowed=False,
            state="suspended",
            reason="subscription_suspended",
            subscription_status=subscription.status,
            coverage_start=coverage_start,
            coverage_end=coverage_end,
            days_remaining=remaining,
            message=subscription.suspension_message or "Tu suscripción está suspendida.",
        )

    if subscription.status == Subscription.Status.CANCELED:
        return AccessDecision(
            allowed=False,
            state="canceled",
            reason="subscription_canceled",
            subscription_status=subscription.status,
            coverage_start=coverage_start,
            coverage_end=coverage_end,
            days_remaining=remaining,
            message="Tu suscripción fue cancelada.",
        )

    if coverage_end is None or coverage_start is None:
        return AccessDecision(
            allowed=False,
            state="pending",
            reason="subscription_pending",
            subscription_status=subscription.status,
            coverage_start=coverage_start,
            coverage_end=coverage_end,
            days_remaining=0,
            message="Tu suscripción está pendiente de un pago aprobado.",
        )

    if today > coverage_end:
        return AccessDecision(
            allowed=False,
            state="expired",
            reason="subscription_expired",
            subscription_status=subscription.status,
            coverage_start=coverage_start,
            coverage_end=coverage_end,
            days_remaining=0,
            message="Tu suscripción venció. Realiza un pago para continuar.",
        )

    return AccessDecision(
        allowed=True,
        state="active",
        reason=None,
        subscription_status=subscription.status,
        coverage_start=coverage_start,
        coverage_end=coverage_end,
        days_remaining=remaining,
        message="Tu suscripción está activa.",
    )
