"""Manual coverage extension services."""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.common import dates
from apps.common.models import AdminAuditLog

from ..exceptions import (
    ExtensionWouldEndCoverage,
    FirstPaymentRequired,
    InvalidExtension,
    SubscriptionCanceledError,
)
from ..models import Subscription, SubscriptionEvent, SubscriptionExtension
from .subscriptions import record_admin_audit, record_subscription_event, snapshot_subscription


@transaction.atomic
def create_extension(
    *,
    subscription_id,
    actor,
    days: int,
    reason: str,
    request_id: str = "",
    ip_address: str | None = None,
    today=None,
) -> SubscriptionExtension:
    today = today or dates.business_today()
    reason = (reason or "").strip()
    if not isinstance(days, int):
        raise InvalidExtension("La cantidad de d?as debe ser un entero.")
    if days == 0 or days < -365 or days > 365:
        raise InvalidExtension("La cantidad de d?as debe estar entre -365 y 365, y no puede ser 0.")
    if len(reason) < 5 or len(reason) > 500:
        raise InvalidExtension("El motivo debe tener entre 5 y 500 caracteres.")

    subscription = (
        Subscription.objects.select_for_update()
        .select_related("user", "plan")
        .get(pk=subscription_id)
    )

    if subscription.status == Subscription.Status.CANCELED:
        raise SubscriptionCanceledError()
    if subscription.coverage_end is None or subscription.coverage_start is None:
        raise FirstPaymentRequired()

    before_sub = snapshot_subscription(subscription)
    previous_start = subscription.coverage_start
    previous_end = subscription.coverage_end
    coverage_expired = today > previous_end

    if coverage_expired:
        # BR-SUB-046/047: expired coverage extension starts today and must be positive.
        if days < 0:
            raise InvalidExtension("Una extensi?n sobre cobertura vencida debe ser positiva.")
        new_start = today
        new_end = today + timedelta(days=days - 1)
    else:
        new_start = previous_start
        new_end = previous_end + timedelta(days=days)

    # BR-SUB-048
    if new_end < previous_start:
        raise ExtensionWouldEndCoverage("La extensi?n no puede dejar la cobertura antes de su inicio.")
    if subscription.status == Subscription.Status.ACTIVE and new_end < today:
        raise ExtensionWouldEndCoverage("Un ajuste negativo no puede dejar una suscripci?n activa vencida en el pasado.")

    extension = SubscriptionExtension.objects.create(
        subscription=subscription,
        granted_by=actor,
        days=days,
        previous_coverage_start=previous_start,
        previous_coverage_end=previous_end,
        new_coverage_start=new_start,
        new_coverage_end=new_end,
        reason=reason,
    )

    subscription.coverage_start = new_start
    subscription.coverage_end = new_end
    subscription.billing_anchor_day = new_end.day

    # Status transition rules
    if subscription.status == Subscription.Status.SUSPENDED:
        # BR-SUB-047: keep suspended.
        pass
    elif coverage_expired and days > 0:
        subscription.status = Subscription.Status.ACTIVE
    elif subscription.status == Subscription.Status.ACTIVE and today > new_end:
        # Defensive; BR-SUB-048 should prevent this for active.
        subscription.status = Subscription.Status.EXPIRED
    elif subscription.status == Subscription.Status.EXPIRED and today <= new_end:
        subscription.status = Subscription.Status.ACTIVE

    subscription.save(
        update_fields=[
            "coverage_start",
            "coverage_end",
            "billing_anchor_day",
            "status",
            "updated_at",
        ]
    )

    record_subscription_event(
        subscription=subscription,
        extension=extension,
        event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXTENDED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="Cobertura ajustada manualmente.",
        metadata={
            "days": days,
            "previous_coverage_start": previous_start.isoformat(),
            "previous_coverage_end": previous_end.isoformat(),
            "new_coverage_start": new_start.isoformat(),
            "new_coverage_end": new_end.isoformat(),
        },
    )
    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.SUBSCRIPTION_EXTENDED,
        target_type=AdminAuditLog.TargetType.EXTENSION,
        target_id=extension.id,
        reason=reason,
        before=before_sub,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return extension
