from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.common import dates
from apps.common.models import AdminAuditLog
from apps.subscriptions.models import Subscription, SubscriptionEvent, SubscriptionPayment, SubscriptionPlan
from apps.subscriptions.services.payments import approve_payment, register_payment
from apps.subscriptions.services.subscriptions import create_pending_subscription, record_admin_audit, record_subscription_event, snapshot_subscription
from apps.users.models import User


@dataclass
class BootstrapAccount:
    user_id: str
    email: str
    method: str
    reference: str = ''
    note: str = ''


def _parse_activation_dt(activation_date_str: str):
    d = datetime.strptime(activation_date_str, '%Y-%m-%d').date()
    return timezone.make_aware(datetime(d.year, d.month, d.day, 12, 0, 0), dates.BOGOTA)


def validate_bootstrap_manifest(manifest: dict) -> dict:
    if not isinstance(manifest, dict):
        raise ValueError('Manifest must be a JSON object.')
    activation_date = manifest.get('activation_date')
    if not activation_date:
        raise ValueError('activation_date is required (YYYY-MM-DD).')
    _parse_activation_dt(activation_date)

    actor_email = (manifest.get('actor_email') or '').strip().lower()
    if not actor_email:
        raise ValueError('actor_email is required.')

    accounts = manifest.get('accounts')
    if not isinstance(accounts, list) or len(accounts) != 2:
        raise ValueError('Exactly 2 accounts are required.')
    seen_ids = set()
    seen_emails = set()
    normalized = []
    for item in accounts:
        uid = str(item.get('user_id') or '').strip()
        email = str(item.get('email') or '').strip().lower()
        method = str(item.get('method') or '').strip()
        reference = str(item.get('reference') or '').strip()
        note = str(item.get('note') or '').strip()
        if not uid or not email:
            raise ValueError('Each account requires user_id and email.')
        if method not in {SubscriptionPayment.Method.NEQUI, SubscriptionPayment.Method.CASH}:
            raise ValueError('Each account requires method nequi or cash.')
        if uid in seen_ids or email in seen_emails:
            raise ValueError('Duplicate account in manifest.')
        seen_ids.add(uid); seen_emails.add(email)
        normalized.append({'user_id': uid, 'email': email, 'method': method, 'reference': reference, 'note': note})
    return {'activation_date': activation_date, 'actor_email': actor_email, 'accounts': normalized}


def bootstrap_d01(*, manifest: dict, apply: bool = False, confirm_real_payment: bool = False) -> dict:
    data = validate_bootstrap_manifest(manifest)
    if apply and not confirm_real_payment:
        raise ValueError('Refusing to apply D-01 bootstrap without --confirm-real-payment.')

    activation_dt = _parse_activation_dt(data['activation_date'])
    activation_date = activation_dt.date()
    result = {'apply': apply, 'activation_date': activation_date.isoformat(), 'accounts': [], 'errors': []}

    actor = User.objects.filter(email__iexact=data['actor_email']).first()
    if actor is None:
        raise ValueError('actor_email user not found.')
    if not (actor.is_staff or actor.is_superuser):
        raise ValueError('actor must be staff/superuser.')

    plan = SubscriptionPlan.objects.filter(is_active=True).order_by('-created_at').first()
    if plan is None:
        raise ValueError('No active subscription plan found.')
    if Decimal(str(plan.amount)) != Decimal('10000.00') or plan.currency != 'COP':
        raise ValueError('Active plan must be 10000.00 COP for D-01 bootstrap.')

    # Resolve and validate users
    resolved = []
    for item in data['accounts']:
        user = User.objects.filter(pk=item['user_id']).first()
        if user is None:
            raise ValueError(f"User not found for user_id={item['user_id']}.")
        if user.email.lower() != item['email']:
            raise ValueError(f"Email mismatch for user_id={item['user_id']}.")
        bootstrap_key = f"d01:{user.id}"
        existing = SubscriptionPayment.objects.filter(user=user, bootstrap_key=bootstrap_key).first()
        sub = Subscription.objects.filter(user=user).first()
        if existing is None:
            # refuse unsafe states
            if SubscriptionPayment.objects.filter(user=user, status=SubscriptionPayment.Status.APPROVED).exists():
                raise ValueError(f'User {user.id} already has approved payments; D-01 bootstrap refused.')
            if sub and (sub.coverage_end is not None or sub.status in {Subscription.Status.ACTIVE, Subscription.Status.SUSPENDED, Subscription.Status.CANCELED, Subscription.Status.EXPIRED}):
                raise ValueError(f'User {user.id} has incompatible subscription state for D-01 bootstrap.')
            if SubscriptionPayment.objects.filter(user=user, status=SubscriptionPayment.Status.PENDING).exists():
                raise ValueError(f'User {user.id} has a pending payment; resolve before D-01 bootstrap.')
        resolved.append({'user': user, 'item': item, 'bootstrap_key': bootstrap_key, 'existing': existing})

    # Check for conflicts
    for r in resolved:
        ex = r['existing']
        if ex is not None:
            if ex.status != SubscriptionPayment.Status.APPROVED or str(ex.amount) != '10000.00' or ex.currency != 'COP':
                raise ValueError(f"Inconsistent existing bootstrap payment for user {r['user'].id}.")

    existing_count = sum(1 for r in resolved if r['existing'] is not None)
    if 0 < existing_count < len(resolved):
        raise ValueError('Partial D-01 state detected (one account applied, other not). Manual review required.')

    if not apply:
        for r in resolved:
            sub = Subscription.objects.filter(user=r['user']).first()
            result['accounts'].append({
                'user_id': str(r['user'].id),
                'email': r['user'].email,
                'method': r['item']['method'],
                'bootstrap_key': r['bootstrap_key'],
                'existing_bootstrap_payment': str(r['existing'].id) if r['existing'] else None,
                'subscription_exists': bool(sub),
                'subscription_status': sub.status if sub else None,
            })
        return result

    with transaction.atomic():
        for r in resolved:
            user = r['user']
            item = r['item']
            bootstrap_key = r['bootstrap_key']
            existing = r['existing']
            if existing is not None:
                result['accounts'].append({'user_id': str(user.id), 'email': user.email, 'status': 'already_applied', 'payment_id': str(existing.id)})
                continue

            sub = Subscription.objects.filter(user=user).select_for_update().first()
            if sub is None:
                sub = create_pending_subscription(user=user, plan=plan, actor=actor, reason='d01_bootstrap')
            else:
                # lock existing
                sub = Subscription.objects.select_for_update().get(pk=sub.pk)

            # Create approved bootstrap payment manually (need bootstrap_key and controlled approval date)
            payment = SubscriptionPayment.objects.create(
                subscription=sub,
                user=user,
                plan=plan,
                amount=plan.amount,
                expected_amount=plan.amount,
                currency=SubscriptionPlan.Currency.COP,
                method=item['method'],
                status=SubscriptionPayment.Status.PENDING,
                source=SubscriptionPayment.Source.ADMIN_MANUAL,
                reference=item.get('reference', ''),
                note=item.get('note', ''),
                created_by=actor,
                bootstrap_key=bootstrap_key,
            )
            approved = approve_payment(payment_id=payment.id, actor=actor, approved_at=activation_dt, review_note='Bootstrap D-01')
            # Add bootstrap-specific event/audit
            record_subscription_event(
                subscription=Subscription.objects.get(pk=sub.pk),
                payment=approved,
                event_type=SubscriptionEvent.EventType.BOOTSTRAP_PAYMENT_REGISTERED,
                actor=actor,
                actor_type=SubscriptionEvent.ActorType.ADMIN,
                message='Pago inicial D-01 registrado y aprobado.',
                metadata={'bootstrap_key': bootstrap_key, 'activation_date': activation_date.isoformat()},
            )
            record_admin_audit(
                actor=actor,
                action=AdminAuditLog.Action.BOOTSTRAP_PAYMENT_REGISTERED,
                target_type=AdminAuditLog.TargetType.PAYMENT,
                target_id=approved.id,
                reason='Bootstrap D-01',
                after={'bootstrap_key': bootstrap_key, 'user_id': str(user.id), 'amount': str(approved.amount), 'method': approved.method},
            )
            result['accounts'].append({'user_id': str(user.id), 'email': user.email, 'status': 'applied', 'payment_id': str(approved.id)})

    return result
