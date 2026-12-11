"""Payment domain services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.common import dates
from apps.common.models import AdminAuditLog

from ..exceptions import (
    DuplicatePaymentReference,
    InvalidPaymentTransition,
    PaymentFollowedByExtension,
    PaymentNotLatest,
    PaymentNotPending,
    PendingPaymentExists,
    SubscriptionCanceledError,
)
from ..models import Subscription, SubscriptionEvent, SubscriptionPayment, SubscriptionPlan
from .periods import calculate_period
from .subscriptions import record_admin_audit, record_subscription_event, snapshot_subscription


def _local_date(dt: datetime) -> date:
    return timezone.localtime(dt, dates.BOGOTA).date()


def _normalize_reference(value: str | None) -> str:
    return (value or "").strip()


def _normalize_note(value: str | None) -> str:
    return (value or "").strip()


def _normalize_reason(value: str | None, *, field_name: str = "motivo") -> str:
    value = (value or "").strip()
    if len(value) < 5:
        raise InvalidPaymentTransition(f"El {field_name} debe tener al menos 5 caracteres.")
    return value


def _money(value) -> Decimal:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise InvalidPaymentTransition("El monto no es válido.") from exc
    if amount != amount.quantize(Decimal("0.01")):
        raise InvalidPaymentTransition("El monto debe tener máximo dos decimales.")
    if amount <= 0:
        raise InvalidPaymentTransition("El monto debe ser mayor que cero.")
    return amount


def _get_active_plan() -> SubscriptionPlan:
    plan = SubscriptionPlan.objects.filter(is_active=True).order_by("-created_at").first()
    if plan is None:
        raise InvalidPaymentTransition("No hay un plan de suscripción activo.")
    return plan


def _validate_method(method: str) -> str:
    if method not in {SubscriptionPayment.Method.NEQUI, SubscriptionPayment.Method.CASH}:
        raise InvalidPaymentTransition("El método de pago no es válido.")
    return method


def _ensure_no_pending_payment(user) -> None:
    if SubscriptionPayment.objects.filter(user=user, status=SubscriptionPayment.Status.PENDING).exists():
        raise PendingPaymentExists()


def _ensure_reference_available(*, user, method: str, reference: str, exclude_id=None) -> None:
    if not reference:
        return
    qs = SubscriptionPayment.objects.filter(
        method=method,
        reference=reference,
        status__in=[SubscriptionPayment.Status.PENDING, SubscriptionPayment.Status.APPROVED],
    )
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    if method == SubscriptionPayment.Method.NEQUI:
        if qs.exists():
            raise DuplicatePaymentReference()
    else:
        if qs.filter(user=user).exists():
            raise DuplicatePaymentReference()


def _lock_subscription_for_payment(subscription_id) -> Subscription:
    return (
        Subscription.objects.select_for_update()
        .select_related("user", "plan")
        .get(pk=subscription_id)
    )


def _lock_payment(payment_id) -> SubscriptionPayment:
    return (
        SubscriptionPayment.objects.select_for_update()
        .select_related("subscription", "subscription__user", "user", "plan")
        .get(pk=payment_id)
    )


@transaction.atomic
def register_payment(
    *,
    subscription: Subscription,
    actor,
    method: str,
    source: str = SubscriptionPayment.Source.USER_REPORT,
    reference: str = "",
    note: str = "",
    reported_paid_at: date | None = None,
    amount: Decimal | None = None,
    amount_override_reason: str = "",
    review_note: str = "",
    request_id: str = "",
    ip_address: str | None = None,
) -> SubscriptionPayment:
    """Register a pending manual payment.

    User reports always use the active plan amount. Admin manual payments may
    override amount but must provide an override reason.
    """
    locked_subscription = _lock_subscription_for_payment(subscription.pk)
    if locked_subscription.status == Subscription.Status.CANCELED:
        raise SubscriptionCanceledError()

    method = _validate_method(method)
    reference = _normalize_reference(reference)
    note = _normalize_note(note)
    review_note = _normalize_note(review_note)
    amount_override_reason = _normalize_note(amount_override_reason)
    source = source or SubscriptionPayment.Source.USER_REPORT
    if source not in {SubscriptionPayment.Source.USER_REPORT, SubscriptionPayment.Source.ADMIN_MANUAL}:
        raise InvalidPaymentTransition("El origen del pago no es válido.")

    _ensure_no_pending_payment(locked_subscription.user)
    _ensure_reference_available(user=locked_subscription.user, method=method, reference=reference)

    plan = _get_active_plan()
    expected_amount = _money(plan.amount)
    if source == SubscriptionPayment.Source.USER_REPORT:
        final_amount = expected_amount
        amount_override_reason = ""
    else:
        final_amount = _money(amount if amount is not None else expected_amount)
        if final_amount != expected_amount and len(amount_override_reason) < 5:
            raise InvalidPaymentTransition("Debes indicar un motivo para el ajuste de monto.")

    if reported_paid_at is not None and reported_paid_at > dates.business_today():
        raise InvalidPaymentTransition("La fecha reportada no puede ser futura.")

    try:
        payment = SubscriptionPayment.objects.create(
            subscription=locked_subscription,
            user=locked_subscription.user,
            plan=plan,
            amount=final_amount,
            expected_amount=expected_amount,
            currency=SubscriptionPlan.Currency.COP,
            method=method,
            status=SubscriptionPayment.Status.PENDING,
            source=source,
            reference=reference,
            note=note,
            reported_paid_at=reported_paid_at,
            created_by=actor,
            review_note=review_note,
            amount_override_reason=amount_override_reason,
        )
    except IntegrityError as exc:
        # Covers race conditions for unique pending/reference constraints.
        raise PendingPaymentExists() from exc

    record_subscription_event(
        subscription=locked_subscription,
        payment=payment,
        event_type=SubscriptionEvent.EventType.PAYMENT_REPORTED,
        actor=actor,
        actor_type=(
            SubscriptionEvent.ActorType.ADMIN
            if getattr(actor, "is_staff", False)
            else SubscriptionEvent.ActorType.USER
        ),
        message="Pago registrado y pendiente de revisión.",
        metadata={
            "payment_id": str(payment.id),
            "method": payment.method,
            "amount": str(payment.amount),
            "source": payment.source,
        },
    )
    if getattr(actor, "is_staff", False):
        record_admin_audit(
            actor=actor,
            action=AdminAuditLog.Action.PAYMENT_RECORDED,
            target_type=AdminAuditLog.TargetType.PAYMENT,
            target_id=payment.id,
            reason=note or review_note or "Registro de pago.",
            after={
                "status": payment.status,
                "method": payment.method,
                "amount": str(payment.amount),
                "expected_amount": str(payment.expected_amount),
                "user_id": str(payment.user_id),
                "subscription_id": str(payment.subscription_id),
            },
            request_id=request_id,
            ip_address=ip_address,
        )
    return payment


def _recalculate_subscription_coverage(subscription: Subscription) -> None:
    """Rebuild coverage from remaining approved payments.

    Used by void flow. Extensions after a voided latest payment are blocked by
    business rules, so approved payments are sufficient here.
    """
    approved = list(
        SubscriptionPayment.objects.filter(
            subscription=subscription,
            status=SubscriptionPayment.Status.APPROVED,
        ).order_by('period_start', 'approved_at', 'created_at')
    )
    if not approved:
        subscription.coverage_start = None
        subscription.coverage_end = None
        subscription.billing_anchor_day = None
        if subscription.status != Subscription.Status.SUSPENDED:
            subscription.status = Subscription.Status.PENDING
        return

    first = approved[0]
    last = approved[-1]
    subscription.coverage_start = first.period_start
    subscription.coverage_end = last.period_end
    subscription.billing_anchor_day = last.anchor_day_after
    if subscription.status != Subscription.Status.SUSPENDED:
        subscription.status = (
            Subscription.Status.ACTIVE
            if dates.business_today() <= last.period_end
            else Subscription.Status.EXPIRED
        )


@transaction.atomic
def approve_payment(
    *,
    payment_id,
    actor,
    approved_at: datetime | None = None,
    review_note: str = "",
    request_id: str = "",
    ip_address: str | None = None,
) -> SubscriptionPayment:
    approved_at = approved_at or timezone.now()
    review_note = _normalize_note(review_note)

    payment = _lock_payment(payment_id)
    subscription = _lock_subscription_for_payment(payment.subscription_id)

    if payment.user_id != subscription.user_id:
        raise InvalidPaymentTransition("El pago no pertenece al usuario de la suscripci?n.")

    if payment.status == SubscriptionPayment.Status.APPROVED:
        return payment
    if payment.status != SubscriptionPayment.Status.PENDING:
        raise InvalidPaymentTransition("Solo se puede aprobar un pago pendiente.")

    if subscription.status == Subscription.Status.CANCELED:
        raise SubscriptionCanceledError()

    approval_date = _local_date(approved_at)
    period = calculate_period(
        approval_date=approval_date,
        coverage_end=subscription.coverage_end,
        billing_anchor_day=subscription.billing_anchor_day,
    )

    # Safety against overlaps/races beyond partial unique constraints.
    overlap = SubscriptionPayment.objects.filter(
        subscription=subscription,
        status=SubscriptionPayment.Status.APPROVED,
    ).filter(
        period_start__lte=period.end,
        period_end__gte=period.start,
    ).exclude(pk=payment.pk).exists()
    if overlap:
        raise InvalidPaymentTransition("El periodo calculado se solapa con otro pago aprobado.")

    before_sub = snapshot_subscription(subscription)
    payment.status = SubscriptionPayment.Status.APPROVED
    payment.approved_at = approved_at
    payment.approved_by = actor
    payment.review_note = review_note
    payment.period_start = period.start
    payment.period_end = period.end
    payment.anchor_day_after = period.anchor_day
    payment.rejected_at = None
    payment.rejected_by = None
    payment.rejection_reason = None
    payment.save(
        update_fields=[
            "status",
            "approved_at",
            "approved_by",
            "review_note",
            "period_start",
            "period_end",
            "anchor_day_after",
            "rejected_at",
            "rejected_by",
            "rejection_reason",
            "updated_at",
        ]
    )

    was_first_approved = subscription.coverage_end is None
    if subscription.coverage_start is None:
        subscription.coverage_start = period.start
    subscription.coverage_end = period.end
    subscription.billing_anchor_day = period.anchor_day
    if subscription.status != Subscription.Status.SUSPENDED:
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
        payment=payment,
        event_type=SubscriptionEvent.EventType.PAYMENT_APPROVED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="Pago aprobado.",
        metadata={
            "payment_id": str(payment.id),
            "period_start": period.start.isoformat(),
            "period_end": period.end.isoformat(),
            "anchor_day": period.anchor_day,
            "amount": str(payment.amount),
        },
    )
    activation_event = (
        SubscriptionEvent.EventType.SUBSCRIPTION_ACTIVATED
        if was_first_approved
        else SubscriptionEvent.EventType.SUBSCRIPTION_RENEWED
    )
    if subscription.status != Subscription.Status.SUSPENDED:
        record_subscription_event(
            subscription=subscription,
            payment=payment,
            event_type=activation_event,
            actor=actor,
            actor_type=SubscriptionEvent.ActorType.ADMIN,
            message="Suscripci?n activada." if was_first_approved else "Suscripci?n renovada.",
            metadata={
                "coverage_start": subscription.coverage_start.isoformat(),
                "coverage_end": subscription.coverage_end.isoformat(),
            },
        )

    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.PAYMENT_APPROVED,
        target_type=AdminAuditLog.TargetType.PAYMENT,
        target_id=payment.id,
        reason=review_note or "Aprobaci?n de pago.",
        before=before_sub,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return payment


@transaction.atomic
def reject_payment(
    *,
    payment_id,
    actor,
    reason: str,
    review_note: str = "",
    request_id: str = "",
    ip_address: str | None = None,
) -> SubscriptionPayment:
    reason = _normalize_reason(reason, field_name="motivo de rechazo")
    review_note = _normalize_note(review_note)
    payment = _lock_payment(payment_id)
    subscription = _lock_subscription_for_payment(payment.subscription_id)

    if payment.status == SubscriptionPayment.Status.REJECTED:
        return payment
    if payment.status != SubscriptionPayment.Status.PENDING:
        raise InvalidPaymentTransition("Solo se puede rechazar un pago pendiente.")

    before_sub = snapshot_subscription(subscription)
    payment.status = SubscriptionPayment.Status.REJECTED
    payment.rejected_at = timezone.now()
    payment.rejected_by = actor
    payment.rejection_reason = reason
    payment.review_note = review_note
    payment.save(
        update_fields=[
            "status",
            "rejected_at",
            "rejected_by",
            "rejection_reason",
            "review_note",
            "updated_at",
        ]
    )
    record_subscription_event(
        subscription=subscription,
        payment=payment,
        event_type=SubscriptionEvent.EventType.PAYMENT_REJECTED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="Pago rechazado.",
        metadata={"payment_id": str(payment.id), "reason": reason},
    )
    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.PAYMENT_REJECTED,
        target_type=AdminAuditLog.TargetType.PAYMENT,
        target_id=payment.id,
        reason=reason,
        before=before_sub,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return payment


@transaction.atomic
def void_payment(
    *,
    payment_id,
    actor,
    reason: str,
    request_id: str = "",
    ip_address: str | None = None,
) -> SubscriptionPayment:
    reason = _normalize_reason(reason, field_name="motivo de anulaci?n")
    payment = _lock_payment(payment_id)
    subscription = _lock_subscription_for_payment(payment.subscription_id)

    if payment.status == SubscriptionPayment.Status.VOIDED:
        return payment
    if payment.status != SubscriptionPayment.Status.APPROVED:
        raise InvalidPaymentTransition("Solo se puede anular un pago aprobado.")

    latest = (
        SubscriptionPayment.objects.filter(
            subscription=subscription,
            status=SubscriptionPayment.Status.APPROVED,
        )
        .order_by("-period_start", "-approved_at", "-created_at")
        .first()
    )
    if latest is None or latest.pk != payment.pk:
        raise PaymentNotLatest()

    has_extension_after = subscription.extensions.filter(created_at__gt=payment.approved_at).exists()
    if has_extension_after:
        raise PaymentFollowedByExtension()

    before_sub = snapshot_subscription(subscription)
    payment.status = SubscriptionPayment.Status.VOIDED
    payment.voided_at = timezone.now()
    payment.voided_by = actor
    payment.void_reason = reason
    payment.save(
        update_fields=[
            "status",
            "voided_at",
            "voided_by",
            "void_reason",
            "updated_at",
        ]
    )

    _recalculate_subscription_coverage(subscription)
    # keep suspension state; _recalculate won't override suspended.
    if subscription.status == Subscription.Status.SUSPENDED:
        # preserve coverage recalculation but not status change
        pass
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
        payment=payment,
        event_type=SubscriptionEvent.EventType.PAYMENT_VOIDED,
        actor=actor,
        actor_type=SubscriptionEvent.ActorType.ADMIN,
        message="Pago anulado.",
        metadata={"payment_id": str(payment.id), "reason": reason},
    )
    record_admin_audit(
        actor=actor,
        action=AdminAuditLog.Action.PAYMENT_VOIDED,
        target_type=AdminAuditLog.TargetType.PAYMENT,
        target_id=payment.id,
        reason=reason,
        before=before_sub,
        after=snapshot_subscription(subscription),
        request_id=request_id,
        ip_address=ip_address,
    )
    return payment
