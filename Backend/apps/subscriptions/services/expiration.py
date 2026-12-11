"""Expiration and reconciliation services."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from apps.common import dates

from ..models import Subscription, SubscriptionEvent
from .subscriptions import record_subscription_event, snapshot_subscription


def _already_marked_expired(subscription: Subscription) -> bool:
    last = (
        subscription.events.filter(event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXPIRED)
        .order_by('-created_at')
        .first()
    )
    if last is None:
        return False
    # If an expiration event exists for the same coverage end, do not duplicate.
    return last.metadata.get('coverage_end') == (
        subscription.coverage_end.isoformat() if subscription.coverage_end else None
    )


@transaction.atomic
def expire_due_subscriptions(*, today=None, now=None) -> dict:
    """Mark due subscriptions as expired.

    - active/pending with coverage_end < today => expired + event.
    - suspended stays suspended (BR-SUB-063); no status change.
    - canceled unchanged.
    - idempotent: repeated runs do not duplicate events for same coverage_end.
    """
    today = today or dates.business_today()
    now = now or timezone.now()

    qs = (
        Subscription.objects.select_for_update()
        .select_related('user')
        .filter(
            status__in=[Subscription.Status.ACTIVE, Subscription.Status.PENDING],
            coverage_end__isnull=False,
            coverage_end__lt=today,
        )
        .order_by('id')
    )

    expired_ids = []
    skipped_ids = []
    for subscription in qs:
        before = snapshot_subscription(subscription)
        if _already_marked_expired(subscription):
            # Status may already be pending/active inconsistently; still normalize status.
            if subscription.status != Subscription.Status.EXPIRED:
                subscription.status = Subscription.Status.EXPIRED
                subscription.save(update_fields=['status', 'updated_at'])
            skipped_ids.append(str(subscription.id))
            continue

        subscription.status = Subscription.Status.EXPIRED
        subscription.save(update_fields=['status', 'updated_at'])
        record_subscription_event(
            subscription=subscription,
            event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXPIRED,
            actor=None,
            actor_type=SubscriptionEvent.ActorType.SYSTEM,
            message='Suscripci?n vencida por fin de cobertura.',
            metadata={
                'coverage_end': subscription.coverage_end.isoformat(),
                'expired_on': today.isoformat(),
                'previous_status': before['status'],
            },
        )
        expired_ids.append(str(subscription.id))

    return {
        'today': today.isoformat(),
        'expired_count': len(expired_ids),
        'expired_ids': expired_ids,
        'skipped_count': len(skipped_ids),
    }
