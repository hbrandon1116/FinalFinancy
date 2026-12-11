"""Subscription lifecycle services."""

from __future__ import annotations

from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.common import dates
from apps.common.models import AdminAuditLog

from ..exceptions import (
    CannotSuspendStaff,
    InvalidSubscriptionTransition,
    SubscriptionCanceledError,
    SubscriptionNotFound,
)
from ..models import Subscription, SubscriptionEvent, SubscriptionPlan
from .access import evaluate_access


def record_subscription_event(
    *,
    subscription: Subscription,
    event_type: str,
    actor=None,
    actor_type: str = SubscriptionEvent.ActorType.SYSTEM,
    message: str,
    payment=None,
    extension=None,
    metadata: dict | None = None,
) -> SubscriptionEvent:
    return SubscriptionEvent.objects.create(
        subscription=subscription,
        payment=payment,
        extension=extension,
        actor=actor,
        actor_type=actor_type,
        event_type=event_type,
        message=message,
        metadata=metadata or {},
    )


def record_admin_audit(
    *,
    actor,
    action: str,
    target_type: str,
    target_id: str,
    reason: str = "",
    before: dict | None = None,
    after: dict | None = None,
    request_id: str = "",
    ip_address: str | None = None,
    user_agent: str = "",
) -> AdminAuditLog:
    return AdminAuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        reason=reason,
        before=before,
        after=after,
        request_id=request_id,
        ip_address=ip_address,
        user_agent=user_agent,
    )


def get_subscription_for_user(user, *, lock: bool = False) -> Subscription:
    qs = Subscription.objects.select_related("plan", "user")
    if lock:
        qs = qs.select_for_update()
    try:
        return qs.get(user=user)
    except Subscription.DoesNotExist as exc:
        raise SubscriptionNotFound() from exc


def get_subscription_status(user, *, today: date | None = None) -> dict:
    today = today or dates.business_today()
    subscription = get_subscription_for_user(user)
    decision = evaluate_access(user, today=today)
    return {
        "subscription": subscription,
        "access": decision,
        "today": today,
    }


@transaction.atomic
def create_pending_subscription(
    *,
    user,
    plan: SubscriptionPlan | None = None,
    actor=None,
    actor_type: str = SubscriptionEvent.ActorType.SYSTEM,
    reason: str = "",
    request_id: str = "",
) -> Subscription:
    """Create a pending subscription for a user. One per user."""
    existing = Subscription.objects.filter(user=user).first()
    if existing is not None:
        return existing

    if plan is None:
        plan = SubscriptionPlan.objects.filter(is_active=True).order_by("-created_at").first()
    if plan is None:
        raise InvalidSubscriptionTransition("No hay un plan de suscripciÃ³n activo.")

    try:
        subscription = Subscription.objects.create(
            user=user,
            plan=plan,
            status=Subscription.Status.PENDING,
        )
    except IntegrityError:
        return Subscription.objects.get(user=user)
    record_subscription_event(
        subscription=subscription,
        event_type=SubscriptionEvent.EventType.SUBSCRIPTION_CREATED,
        actor=actor,
        actor_type=actor_type,
        message="SuscripciÃ³n creada en estado pendiente.",
        metadata={"plan_id": str(plan.id), "reason": reason},
    )
    if actor is not None and getattr(actor, "is_staff", False):
        record_admin_audit(
            actor=actor,
            action=AdminAuditLog.Action.USER_CREATED if reason == "user_created" else AdminAuditLog.Action.USER_UPDATED,
            target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
            target_id=subscription.id,
            reason=reason or "CreaciÃ³n de suscripciÃ³n pendiente.",
            after={"status": subscription.status, "user_id": str(user.id), "plan_id": str(plan.id)},
            request_id=request_id,
        )
    return subscription


def snapshot_subscription(subscription: Subscription) -> dict:
    return {
        "status": subscription.status,
        "coverage_start": subscription.coverage_start.isoformat() if subscription.coverage_start else None,
        "coverage_end": subscription.coverage_end.isoformat() if subscription.coverage_end else None,
        "billing_anchor_day": subscription.billing_anchor_day,
        "suspended_at": subscription.suspended_at.isoformat() if subscription.suspended_at else None,
        "suspended_by_id": str(subscription.suspended_by_id) if subscription.suspended_by_id else None,
        "canceled_at": subscription.canceled_at.isoformat() if subscription.canceled_at else None,
    }


@transaction.atomic
def suspend_subscription(
    *,
    subscription_id,
    actor,
    reason: str,
    user_message: str,
    request_id: str = "",
    ip_address: str | None = None,
) -> Subscription:
    reason = (reason or "").strip()
    user_message = (user_message or "").strip()
    if len(reason) < 5:
        raise InvalidSubscriptionTransition("El motivo de suspensiÃ³n debe tener al menos 5 caracteres.")
    if len(user_message) < 5:
        raise InvalidSubscriptionTransition("El mensaje visible debe tener al menos 5 caracteres.")

    subscription = (
        Subscription.objects.select_for_update()
        .select_related("user", "plan")
        .get(pk=subscription_id)
    )
    if subscription.status == Subscription.Status.CANCELED:
        raise SubscriptionCanceledError()
    if subscription.user.is_staff or subscription.user.is_superuser:
        raise CannotSuspendStaff()

    before = snapshot_subscription(subscription)
    now = timezone.now()

    if subscription.status == Subscription.Status.SUSPENDED:
        # Idempotent; update message/reason if different and audit.
        changed = (
            subscription.suspension_reason != reason
            or subscription.suspension_message != user_message
        )
        if changed:
            subscription.suspension_reason = reason
            subscription.suspension_message = user_message
            subscription.save(update_fields=["suspension_reason", "suspension_message", "updated_at"])
            record_subscription_event(
                subscription=subscription,
                event_type=SubscriptionEvent.EventType.SUSPENSION_MESSAGE_UPDATED,
                actor=actor,
                actor_type=SubscriptionEvent.ActorType.ADMIN,
                message="Mensaje de suspensiÃ³n actualizado.",
                metadata={"before": before, "after": snapshot_subscription(subscription)},
            )
            record_admin_audit(
                actor=actor,
                action=AdminAuditLog.Action.SUBSCRIPTION_SUSPENDED,
                target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
                target_id=subscription.id,
                reason=reason,
                before=before,
                after=snapshot_subscription(subscription),
                request_id=request_id,
                ip_address=ip_address,
            )
        return subscription

    if subscription.status not in {
        Subscription.Status.PENDING,
        Subscription.Status.ACTIVE,
        Subscription.Status.EXPIRED,
    }:
        raise InvalidSubscriptionTransition()

    subscription.status = Subscription.Status.SUSPENDED
    subscription.suspended_at = now
    subscription.suspended_by = actor
    subscription.suspension_reason = reason
    subscription.suspension_message = user_message
    subscription.reactivated_at = None
    subscription.save(
        update_fields=[
            "status",
            "suspended_at",
            "suspended_by",
            "suspension_reason",
            "suspension_message",
            "reactivated_at",
            "updated_at",
        ]
    )
    record_subscription_event(
        subscription=subscription,
        event_type=SubscriptionEvent.EventType.SUBSCRIPTION_SUSPENDED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="SuscripciÃ³n suspendida por administraciÃ³n.",
        metadata={"reason": reason},
    )
    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.SUBSCRIPTION_SUSPENDED,
        target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
        target_id=subscription.id,
        reason=reason,
        before=before,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return subscription


def _status_after_reactivation(subscription: Subscription, *, today: date) -> str:
    if subscription.coverage_end is None or subscription.coverage_start is None:
        return Subscription.Status.PENDING
    if today > subscription.coverage_end:
        return Subscription.Status.EXPIRED
    return Subscription.Status.ACTIVE


@transaction.atomic
def reactivate_subscription(
    *,
    subscription_id,
    actor,
    reason: str = "",
    request_id: str = "",
    ip_address: str | None = None,
    today: date | None = None,
) -> Subscription:
    today = today or dates.business_today()
    subscription = (
        Subscription.objects.select_for_update()
        .select_related("user", "plan")
        .get(pk=subscription_id)
    )
    if subscription.status == Subscription.Status.CANCELED:
        raise SubscriptionCanceledError()
    if subscription.status != Subscription.Status.SUSPENDED:
        # idempotent: if already not suspended, return current state
        return subscription

    before = snapshot_subscription(subscription)
    subscription.status = _status_after_reactivation(subscription, today=today)
    subscription.suspended_at = None
    subscription.suspended_by = None
    subscription.suspension_reason = ""
    subscription.suspension_message = ""
    subscription.reactivated_at = timezone.now()
    subscription.save(
        update_fields=[
            "status",
            "suspended_at",
            "suspended_by",
            "suspension_reason",
            "suspension_message",
            "reactivated_at",
            "updated_at",
        ]
    )
    record_subscription_event(
        subscription=subscription,
        event_type=SubscriptionEvent.EventType.SUBSCRIPTION_REACTIVATED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="SuscripciÃ³n reactivada por administraciÃ³n.",
        metadata={"reason": reason, "resulting_status": subscription.status},
    )
    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.SUBSCRIPTION_REACTIVATED,
        target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
        target_id=subscription.id,
        reason=reason or "ReactivaciÃ³n administrativa.",
        before=before,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return subscription


@transaction.atomic
def cancel_subscription(
    *,
    subscription_id,
    actor=None,
    actor_type: str = SubscriptionEvent.ActorType.SYSTEM,
    reason: str = "",
    request_id: str = "",
) -> Subscription:
    subscription = (
        Subscription.objects.select_for_update()
        .select_related("user", "plan")
        .get(pk=subscription_id)
    )
    if subscription.status == Subscription.Status.CANCELED:
        return subscription
    if subscription.status == Subscription.Status.SUSPENDED:
        # Canceled by account anonymization flow: do not preserve suspension block semantics.
        pass
    before = snapshot_subscription(subscription)
    now = timezone.now()
    subscription.status = Subscription.Status.CANCELED
    subscription.canceled_at = now
    subscription.cancellation_reason = (reason or "")[:500]
    subscription.suspended_at = None
    subscription.suspended_by = None
    subscription.suspension_reason = ""
    subscription.suspension_message = ""
    subscription.save(
        update_fields=[
            "status",
            "canceled_at",
            "cancellation_reason",
            "suspended_at",
            "suspended_by",
            "suspension_reason",
            "suspension_message",
            "updated_at",
        ]
    )
    record_subscription_event(
        subscription=subscription,
        event_type=SubscriptionEvent.EventType.SUBSCRIPTION_CANCELED,
        actor=actor,
        actor_type=actor_type,
        message="SuscripciÃ³n cancelada.",
        metadata={"reason": reason},
    )
    if actor is not None and getattr(actor, "is_staff", False):
        record_admin_audit(
            actor=actor,
            action=AdminAuditLog.Action.SUBSCRIPTION_CANCELED,
            target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
            target_id=subscription.id,
            reason=reason or "CancelaciÃ³n de suscripciÃ³n.",
            before=before,
            after=snapshot_subscription(subscription),
            request_id=request_id,
        )
    return subscription


