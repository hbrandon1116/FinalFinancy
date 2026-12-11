from datetime import date, datetime
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.subscriptions.exceptions import (
    ExtensionWouldEndCoverage,
    FirstPaymentRequired,
    InvalidExtension,
    InvalidPaymentTransition,
    PaymentFollowedByExtension,
    PaymentNotLatest,
    PendingPaymentExists,
    SubscriptionCanceledError,
)
from apps.subscriptions.models import (
    Subscription,
    SubscriptionEvent,
    SubscriptionPayment,
    SubscriptionPlan,
)
from apps.subscriptions.services.access import evaluate_access
from apps.subscriptions.services.expiration import expire_due_subscriptions
from apps.subscriptions.services.extensions import create_extension
from apps.subscriptions.services.payments import approve_payment, register_payment, reject_payment, void_payment
from apps.subscriptions.services.periods import calculate_period
from apps.subscriptions.services.subscriptions import (
    cancel_subscription,
    create_pending_subscription,
    reactivate_subscription,
    suspend_subscription,
)
from apps.users.models import User


BOGOTA = timezone.get_current_timezone()


def dt(y, m, d, hh=12, mm=0):
    # Use aware datetime; tests run with America/Bogota in settings.
    return timezone.make_aware(datetime(y, m, d, hh, mm))


class ServiceBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email='admin@example.com',
            full_name='Admin User',
            password='AdminPass123!',
        )
        self.user = User.objects.create_user(
            email='user@example.com',
            full_name='Normal User',
            password='UserPass123!',
        )
        self.plan = SubscriptionPlan.objects.create(
            amount=Decimal('10000.00'),
            currency='COP',
            effective_from=date(2026, 1, 1),
            is_active=True,
            created_by=self.admin,
        )

    def make_sub(self, user=None, status=Subscription.Status.PENDING, **kwargs):
        return Subscription.objects.create(
            user=user or self.user,
            plan=self.plan,
            status=status,
            **kwargs,
        )


class PeriodCalculationTests(TestCase):
    def test_first_payment_uses_approval_day_anchor(self):
        p = calculate_period(approval_date=date(2026, 3, 10), coverage_end=None, billing_anchor_day=None)
        self.assertEqual(p.start, date(2026, 3, 10))
        self.assertEqual(p.end, date(2026, 4, 9))
        self.assertEqual(p.anchor_day, 10)

    def test_anchor_29_in_february_non_leap(self):
        p = calculate_period(approval_date=date(2025, 1, 29), coverage_end=None, billing_anchor_day=None)
        self.assertEqual(p.end, date(2025, 2, 27))

    def test_anchor_30_in_february_leap(self):
        p = calculate_period(approval_date=date(2024, 1, 30), coverage_end=None, billing_anchor_day=None)
        self.assertEqual(p.end, date(2024, 2, 28))

    def test_anchor_31_across_months(self):
        p = calculate_period(approval_date=date(2026, 1, 31), coverage_end=None, billing_anchor_day=None)
        self.assertEqual(p.end, date(2026, 2, 27))  # day before Mar anchor clamped to 28? Mar has 31 -> next anchor 31 Mar, end 30 Mar? wait
        # start Jan 31, next month is Feb, anchor_date(2026,2,31)=Feb 28, end is Feb 27.
        self.assertEqual(p.end, date(2026, 2, 27))

    def test_anchor_31_to_march(self):
        p = calculate_period(approval_date=date(2024, 1, 31), coverage_end=None, billing_anchor_day=None)
        # Jan 31 -> next anchor in Feb leap is Feb 29, end Feb 28
        self.assertEqual(p.end, date(2024, 2, 28))

    def test_early_renewal_preserves_anchor(self):
        p = calculate_period(
            approval_date=date(2026, 4, 1),
            coverage_end=date(2026, 4, 9),
            billing_anchor_day=10,
        )
        self.assertEqual(p.start, date(2026, 4, 10))
        self.assertEqual(p.end, date(2026, 5, 9))
        self.assertEqual(p.anchor_day, 10)

    def test_late_renewal_resets_anchor(self):
        p = calculate_period(
            approval_date=date(2026, 4, 15),
            coverage_end=date(2026, 4, 9),
            billing_anchor_day=10,
        )
        self.assertEqual(p.start, date(2026, 4, 15))
        self.assertEqual(p.end, date(2026, 5, 14))
        self.assertEqual(p.anchor_day, 15)

    def test_same_day_renewal(self):
        p = calculate_period(
            approval_date=date(2026, 4, 9),
            coverage_end=date(2026, 4, 9),
            billing_anchor_day=10,
        )
        self.assertEqual(p.start, date(2026, 4, 10))
        self.assertEqual(p.anchor_day, 10)

    def test_year_change(self):
        p = calculate_period(approval_date=date(2026, 12, 15), coverage_end=None, billing_anchor_day=None)
        self.assertEqual(p.start, date(2026, 12, 15))
        self.assertEqual(p.end, date(2027, 1, 14))

    def test_anchor_31_chain(self):
        # Jan 31 start: end Feb 27 (2025). Renewal early from Feb 27 => start Feb 28, anchor 31, next anchor Mar 31 => end Mar 30
        p1 = calculate_period(approval_date=date(2025, 1, 31), coverage_end=None, billing_anchor_day=None)
        self.assertEqual((p1.start, p1.end, p1.anchor_day), (date(2025, 1, 31), date(2025, 2, 27), 31))
        p2 = calculate_period(approval_date=date(2025, 2, 27), coverage_end=p1.end, billing_anchor_day=p1.anchor_day)
        self.assertEqual((p2.start, p2.end, p2.anchor_day), (date(2025, 2, 28), date(2025, 3, 30), 31))


class SubscriptionServiceTests(ServiceBase):
    def test_create_pending_subscription(self):
        sub = create_pending_subscription(user=self.user, plan=self.plan, actor=self.admin)
        self.assertEqual(sub.status, Subscription.Status.PENDING)
        self.assertEqual(sub.user_id, self.user.id)
        self.assertTrue(sub.events.filter(event_type=SubscriptionEvent.EventType.SUBSCRIPTION_CREATED).exists())

    def test_create_pending_is_idempotent(self):
        sub1 = create_pending_subscription(user=self.user, plan=self.plan, actor=self.admin)
        sub2 = create_pending_subscription(user=self.user, plan=self.plan, actor=self.admin)
        self.assertEqual(sub1.id, sub2.id)
        self.assertEqual(Subscription.objects.filter(user=self.user).count(), 1)

    def test_suspend_and_reactivate(self):
        sub = self.make_sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026, 1, 1), coverage_end=date(2026, 12, 31), billing_anchor_day=1)
        suspended = suspend_subscription(subscription_id=sub.id, actor=self.admin, reason='Fraude detectado', user_message='Tu acceso fue suspendido.')
        self.assertEqual(suspended.status, Subscription.Status.SUSPENDED)
        reactivated = reactivate_subscription(subscription_id=sub.id, actor=self.admin, reason='Revisado', today=date(2026, 6, 1))
        self.assertEqual(reactivated.status, Subscription.Status.ACTIVE)
        self.assertIsNone(reactivated.suspended_at)

    def test_reactivate_expired_when_coverage_past(self):
        sub = self.make_sub(status=Subscription.Status.SUSPENDED, coverage_start=date(2026, 1, 1), coverage_end=date(2026, 1, 31), billing_anchor_day=1,
                            suspended_at=timezone.now())
        reactivated = reactivate_subscription(subscription_id=sub.id, actor=self.admin, today=date(2026, 2, 10))
        self.assertEqual(reactivated.status, Subscription.Status.EXPIRED)

    def test_cancel_is_idempotent(self):
        sub = self.make_sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026, 1, 1), coverage_end=date(2026, 12, 31))
        c1 = cancel_subscription(subscription_id=sub.id, actor=self.admin, reason='Baja')
        c2 = cancel_subscription(subscription_id=sub.id, actor=self.admin, reason='Baja')
        self.assertEqual(c1.status, Subscription.Status.CANCELED)
        self.assertEqual(c1.id, c2.id)

    def test_cannot_suspend_canceled(self):
        sub = self.make_sub(status=Subscription.Status.CANCELED)
        with self.assertRaises(SubscriptionCanceledError):
            suspend_subscription(subscription_id=sub.id, actor=self.admin, reason='Motivo', user_message='Mensaje visible')


class PaymentServiceTests(ServiceBase):
    def test_register_nequi_and_approve(self):
        sub = self.make_sub()
        payment = register_payment(subscription=sub, actor=self.user, method='nequi', reference='NEQ123', reported_paid_at=date(2026, 4, 10))
        self.assertEqual(payment.status, SubscriptionPayment.Status.PENDING)
        approved = approve_payment(payment_id=payment.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))
        self.assertEqual(approved.status, SubscriptionPayment.Status.APPROVED)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        self.assertEqual(sub.coverage_start, date(2026, 4, 10))
        self.assertEqual(sub.coverage_end, date(2026, 5, 9))

    def test_register_cash(self):
        sub = self.make_sub()
        payment = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual', amount=Decimal('10000.00'))
        self.assertEqual(payment.method, 'cash')

    def test_reject_payment(self):
        sub = self.make_sub()
        payment = register_payment(subscription=sub, actor=self.user, method='nequi', reference='R1')
        rejected = reject_payment(payment_id=payment.id, actor=self.admin, reason='No se encontr? el pago')
        self.assertEqual(rejected.status, SubscriptionPayment.Status.REJECTED)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.PENDING)

    def test_void_latest_approved_payment(self):
        sub = self.make_sub()
        payment = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual')
        approve_payment(payment_id=payment.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))
        voided = void_payment(payment_id=payment.id, actor=self.admin, reason='Error de registro')
        self.assertEqual(voided.status, SubscriptionPayment.Status.VOIDED)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.PENDING)
        self.assertIsNone(sub.coverage_end)

    def test_duplicate_pending_blocked(self):
        sub = self.make_sub()
        register_payment(subscription=sub, actor=self.user, method='nequi', reference='A1')
        with self.assertRaises(PendingPaymentExists):
            register_payment(subscription=sub, actor=self.user, method='cash')

    def test_invalid_amount(self):
        sub = self.make_sub()
        with self.assertRaises(InvalidPaymentTransition):
            register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual', amount=Decimal('0'))

    def test_payment_for_other_user_not_approvable_cross_subscription(self):
        # Create payment tied to sub1 but attempt to approve after moving relation is impossible by model; ensure user mismatch checked by direct craft
        other = User.objects.create_user(email='other@example.com', full_name='Other User', password='UserPass123!')
        sub1 = self.make_sub(user=self.user)
        sub2 = self.make_sub(user=other)
        payment = register_payment(subscription=sub1, actor=self.user, method='nequi', reference='X1')
        # Tamper relation in-memory/db to simulate mismatch
        SubscriptionPayment.objects.filter(pk=payment.id).update(subscription=sub2)
        with self.assertRaises(InvalidPaymentTransition):
            approve_payment(payment_id=payment.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))

    def test_approve_is_idempotent(self):
        sub = self.make_sub()
        payment = register_payment(subscription=sub, actor=self.user, method='nequi', reference='IDEMP1')
        a1 = approve_payment(payment_id=payment.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))
        a2 = approve_payment(payment_id=payment.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))
        self.assertEqual(a1.id, a2.id)
        sub.refresh_from_db()
        self.assertEqual(sub.coverage_end, date(2026, 5, 9))
        self.assertEqual(SubscriptionPayment.objects.filter(subscription=sub, status=SubscriptionPayment.Status.APPROVED).count(), 1)

    def test_cannot_void_non_latest(self):
        sub = self.make_sub()
        p1 = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual')
        approve_payment(payment_id=p1.id, actor=self.admin, approved_at=dt(2026, 4, 10, 9, 0))
        p2 = register_payment(subscription=sub, actor=self.admin, method='cash', source='admin_manual')
        approve_payment(payment_id=p2.id, actor=self.admin, approved_at=dt(2026, 4, 20, 9, 0))
        with self.assertRaises(PaymentNotLatest):
            void_payment(payment_id=p1.id, actor=self.admin, reason='Error')
