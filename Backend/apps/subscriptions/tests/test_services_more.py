from datetime import date, datetime
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.subscriptions.exceptions import (
    ExtensionWouldEndCoverage,
    FirstPaymentRequired,
    InvalidExtension,
    PaymentFollowedByExtension,
    SubscriptionCanceledError,
)
from apps.subscriptions.models import Subscription, SubscriptionEvent, SubscriptionPayment, SubscriptionPlan
from apps.subscriptions.services.access import evaluate_access
from apps.subscriptions.services.expiration import expire_due_subscriptions
from apps.subscriptions.services.extensions import create_extension
from apps.subscriptions.services.payments import approve_payment, register_payment, reject_payment, void_payment
from apps.subscriptions.services.subscriptions import cancel_subscription, suspend_subscription
from apps.users.models import User


def dt(y, m, d, hh=12, mm=0):
    return timezone.make_aware(datetime(y, m, d, hh, mm))


class MoreBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='admin2@example.com', full_name='Admin Two', password='AdminPass123!')
        self.user = User.objects.create_user(email='user2@example.com', full_name='User Two', password='UserPass123!')
        self.plan = SubscriptionPlan.objects.create(amount=Decimal('10000.00'), currency='COP', effective_from=date(2026,1,1), is_active=True, created_by=self.admin)

    def sub(self, **kwargs):
        defaults = dict(user=self.user, plan=self.plan, status=Subscription.Status.PENDING)
        defaults.update(kwargs)
        return Subscription.objects.create(**defaults)


class AccessEvaluationTests(MoreBase):
    def test_no_subscription(self):
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'subscription_missing')

    def test_pending_subscription(self):
        self.sub(status=Subscription.Status.PENDING)
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'pending')

    def test_active_and_vigente(self):
        self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertTrue(d.allowed)
        self.assertEqual(d.state, 'active')
        self.assertEqual(d.days_remaining, 21)

    def test_expired(self):
        self.sub(status=Subscription.Status.EXPIRED, coverage_start=date(2026,3,1), coverage_end=date(2026,3,31), billing_anchor_day=1)
        d = evaluate_access(self.user, today=date(2026, 4, 1))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'expired')

    def test_suspended(self):
        self.sub(status=Subscription.Status.SUSPENDED, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1, suspended_at=timezone.now(), suspension_message='Suspendida')
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'suspended')

    def test_canceled(self):
        self.sub(status=Subscription.Status.CANCELED)
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'canceled')

    def test_inactive_user_account(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        d = evaluate_access(self.user, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'account_inactive')

    def test_admin_without_subscription_denied(self):
        # admin has no subscription and should not get access by role
        d = evaluate_access(self.admin, today=date(2026, 4, 10))
        self.assertFalse(d.allowed)
        self.assertEqual(d.state, 'subscription_missing')

    def test_admin_with_active_subscription_allowed(self):
        self.sub(user=self.admin, status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        d = evaluate_access(self.admin, today=date(2026, 4, 10))
        self.assertTrue(d.allowed)


class ExtensionServiceTests(MoreBase):
    def test_positive_extension(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        ext = create_extension(subscription_id=sub.id, actor=self.admin, days=5, reason='Compensaci?n por falla', today=date(2026,4,10))
        sub.refresh_from_db()
        self.assertEqual(ext.new_coverage_end, date(2026,5,5))
        self.assertEqual(sub.coverage_end, date(2026,5,5))
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        self.assertTrue(sub.events.filter(event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXTENDED).exists())

    def test_negative_extension(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        ext = create_extension(subscription_id=sub.id, actor=self.admin, days=-2, reason='Ajuste administrativo', today=date(2026,4,10))
        sub.refresh_from_db()
        self.assertEqual(sub.coverage_end, date(2026,4,28))

    def test_invalid_days(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        with self.assertRaises(InvalidExtension):
            create_extension(subscription_id=sub.id, actor=self.admin, days=0, reason='Motivo v?lido', today=date(2026,4,10))

    def test_extension_on_suspended_keeps_suspended(self):
        sub = self.sub(status=Subscription.Status.SUSPENDED, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1, suspended_at=timezone.now())
        create_extension(subscription_id=sub.id, actor=self.admin, days=5, reason='Compensaci?n', today=date(2026,4,10))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.SUSPENDED)
        self.assertEqual(sub.coverage_end, date(2026,5,5))

    def test_extension_requires_approved_payment(self):
        sub = self.sub(status=Subscription.Status.PENDING)
        with self.assertRaises(FirstPaymentRequired):
            create_extension(subscription_id=sub.id, actor=self.admin, days=5, reason='Motivo v?lido', today=date(2026,4,10))

    def test_extension_on_expired_coverage_reactivates_when_not_suspended(self):
        sub = self.sub(status=Subscription.Status.EXPIRED, coverage_start=date(2026,3,1), coverage_end=date(2026,3,31), billing_anchor_day=1)
        create_extension(subscription_id=sub.id, actor=self.admin, days=10, reason='Cortes?a comercial', today=date(2026,4,10))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        self.assertEqual(sub.coverage_start, date(2026,4,10))
        self.assertEqual(sub.coverage_end, date(2026,4,19))

    def test_negative_cannot_end_before_today_for_active(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,10), billing_anchor_day=1)
        with self.assertRaises(ExtensionWouldEndCoverage):
            create_extension(subscription_id=sub.id, actor=self.admin, days=-5, reason='Ajuste', today=date(2026,4,10))


class ExpirationReconciliationTests(MoreBase):
    def test_expires_due_active_subscription(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,3,1), coverage_end=date(2026,3,31), billing_anchor_day=1)
        result = expire_due_subscriptions(today=date(2026,4,1))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.EXPIRED)
        self.assertEqual(result['expired_count'], 1)
        self.assertTrue(sub.events.filter(event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXPIRED).exists())

    def test_repeated_run_no_duplicate_event(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,3,1), coverage_end=date(2026,3,31), billing_anchor_day=1)
        expire_due_subscriptions(today=date(2026,4,1))
        expire_due_subscriptions(today=date(2026,4,1))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.EXPIRED)
        self.assertEqual(sub.events.filter(event_type=SubscriptionEvent.EventType.SUBSCRIPTION_EXPIRED).count(), 1)

    def test_suspended_not_changed(self):
        sub = self.sub(status=Subscription.Status.SUSPENDED, coverage_start=date(2026,3,1), coverage_end=date(2026,3,31), billing_anchor_day=1, suspended_at=timezone.now())
        result = expire_due_subscriptions(today=date(2026,4,1))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.SUSPENDED)
        self.assertEqual(result['expired_count'], 0)


class PaymentRulesMoreTests(MoreBase):
    def test_cannot_approve_canceled(self):
        sub = self.sub(status=Subscription.Status.CANCELED)
        # create payment bypassing service state check not possible; create then cancel
        sub2 = self.sub(user=User.objects.create_user(email='u3@example.com', full_name='U Three', password='UserPass123!'))
        p = register_payment(subscription=sub2, actor=self.admin, method='cash', source='admin_manual')
        cancel_subscription(subscription_id=sub2.id, actor=self.admin, reason='Baja')
        with self.assertRaises(SubscriptionCanceledError):
            approve_payment(payment_id=p.id, actor=self.admin, approved_at=dt(2026,4,10,9,0))

    def test_void_blocked_when_extension_after_payment(self):
        sub = self.sub(status=Subscription.Status.PENDING)
        p = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual')
        approve_payment(payment_id=p.id, actor=self.admin, approved_at=dt(2026,4,10,9,0))
        # create extension after approval
        create_extension(subscription_id=sub.id, actor=self.admin, days=2, reason='Extensi?n posterior', today=date(2026,4,11))
        with self.assertRaises(PaymentFollowedByExtension):
            void_payment(payment_id=p.id, actor=self.admin, reason='Error')

    def test_approval_keeps_suspended_status(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,10), billing_anchor_day=1)
        suspend_subscription(subscription_id=sub.id, actor=self.admin, reason='Sospecha', user_message='Suspendido')
        p = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual')
        approve_payment(payment_id=p.id, actor=self.admin, approved_at=dt(2026,4,10,9,0))
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.SUSPENDED)
        self.assertEqual(sub.coverage_end, date(2026,5,9))
