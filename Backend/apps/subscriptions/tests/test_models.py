from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from apps.common.models import AdminAuditLog
from apps.subscriptions.models import (
    Subscription,
    SubscriptionConfiguration,
    SubscriptionEvent,
    SubscriptionExtension,
    SubscriptionPayment,
    SubscriptionPlan,
)
from apps.users.models import PasswordResetToken

User = get_user_model()


class SubscriptionModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="user@example.com",
            password="SafePass123!",
            full_name="Usuario Uno",
            terms_accepted_at=timezone.now(),
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="AdminPass123!",
            full_name="Admin Uno",
        )
        self.plan = SubscriptionPlan.objects.create(
            amount=Decimal("10000.00"),
            currency=SubscriptionPlan.Currency.COP,
            effective_from=date(2026, 1, 1),
            is_active=True,
            notes="Plan mensual inicial",
            created_by=self.admin,
        )

    def make_subscription(self, **overrides):
        data = {
            "user": self.user,
            "plan": self.plan,
            "status": Subscription.Status.PENDING,
        }
        data.update(overrides)
        return Subscription.objects.create(**data)

    def make_pending_payment(self, subscription=None, **overrides):
        subscription = subscription or self.subscription
        data = {
            "subscription": subscription,
            "user": subscription.user,
            "plan": self.plan,
            "amount": Decimal("10000.00"),
            "expected_amount": Decimal("10000.00"),
            "currency": SubscriptionPlan.Currency.COP,
            "method": SubscriptionPayment.Method.NEQUI,
            "status": SubscriptionPayment.Status.PENDING,
            "source": SubscriptionPayment.Source.USER_REPORT,
            "created_by": subscription.user,
        }
        data.update(overrides)
        return SubscriptionPayment.objects.create(**data)

    def test_create_monthly_plan(self):
        self.assertEqual(self.plan.amount, Decimal("10000.00"))
        self.assertEqual(self.plan.currency, "COP")
        self.assertTrue(self.plan.is_active)

    def test_only_one_active_plan_allowed(self):
        with self.assertRaises(IntegrityError):
            SubscriptionPlan.objects.create(
                amount=Decimal("12000.00"),
                currency=SubscriptionPlan.Currency.COP,
                effective_from=date(2026, 2, 1),
                is_active=True,
            )

    def test_create_pending_subscription(self):
        sub = self.make_subscription()
        self.assertEqual(sub.status, Subscription.Status.PENDING)
        self.assertIsNone(sub.coverage_start)
        self.assertIsNone(sub.coverage_end)
        self.assertEqual(sub.user, self.user)

    def test_one_subscription_per_user(self):
        self.make_subscription()
        with self.assertRaises(IntegrityError):
            self.make_subscription()

    def test_subscription_status_coverage_coherence(self):
        with self.assertRaises(IntegrityError):
            Subscription.objects.create(
                user=self.user,
                plan=self.plan,
                status=Subscription.Status.ACTIVE,
                coverage_start=None,
                coverage_end=None,
            )

    def test_create_pending_payment(self):
        self.subscription = self.make_subscription()
        payment = self.make_pending_payment()
        self.assertEqual(payment.status, SubscriptionPayment.Status.PENDING)
        self.assertEqual(payment.method, SubscriptionPayment.Method.NEQUI)
        self.assertEqual(payment.amount, Decimal("10000.00"))

    def test_only_one_pending_payment_per_user(self):
        self.subscription = self.make_subscription()
        self.make_pending_payment()
        with self.assertRaises(IntegrityError):
            self.make_pending_payment(reference="otra")

    def test_payment_amount_must_be_positive(self):
        self.subscription = self.make_subscription()
        with self.assertRaises(IntegrityError):
            self.make_pending_payment(amount=Decimal("0.00"), expected_amount=Decimal("0.00"))

    def test_approved_payment_requires_period_and_approver(self):
        self.subscription = self.make_subscription()
        with self.assertRaises(IntegrityError):
            SubscriptionPayment.objects.create(
                subscription=self.subscription,
                user=self.user,
                plan=self.plan,
                amount=Decimal("10000.00"),
                expected_amount=Decimal("10000.00"),
                currency="COP",
                method=SubscriptionPayment.Method.CASH,
                status=SubscriptionPayment.Status.APPROVED,
                source=SubscriptionPayment.Source.ADMIN_MANUAL,
                created_by=self.admin,
                # missing approved_at/by and period
            )

    def test_create_approved_payment_with_period(self):
        self.subscription = self.make_subscription()
        payment = SubscriptionPayment.objects.create(
            subscription=self.subscription,
            user=self.user,
            plan=self.plan,
            amount=Decimal("10000.00"),
            expected_amount=Decimal("10000.00"),
            currency="COP",
            method=SubscriptionPayment.Method.CASH,
            status=SubscriptionPayment.Status.APPROVED,
            source=SubscriptionPayment.Source.ADMIN_MANUAL,
            created_by=self.admin,
            approved_at=timezone.now(),
            approved_by=self.admin,
            period_start=date(2026, 12, 10),
            period_end=date(2027, 1, 9),
            anchor_day_after=10,
            bootstrap_key="d01:00000000-0000-0000-0000-000000000001",
        )
        self.assertEqual(payment.status, SubscriptionPayment.Status.APPROVED)
        self.assertEqual(payment.period_end, date(2027, 1, 9))

    def test_bootstrap_key_unique(self):
        self.subscription = self.make_subscription()
        SubscriptionPayment.objects.create(
            subscription=self.subscription,
            user=self.user,
            plan=self.plan,
            amount=Decimal("10000.00"),
            expected_amount=Decimal("10000.00"),
            currency="COP",
            method=SubscriptionPayment.Method.CASH,
            status=SubscriptionPayment.Status.APPROVED,
            source=SubscriptionPayment.Source.ADMIN_MANUAL,
            created_by=self.admin,
            approved_at=timezone.now(),
            approved_by=self.admin,
            period_start=date(2026, 12, 10),
            period_end=date(2027, 1, 9),
            anchor_day_after=10,
            bootstrap_key="d01:same-key",
        )
        other_user = User.objects.create_user(
            email="other@example.com",
            password="SafePass123!",
            full_name="Otro Usuario",
            terms_accepted_at=timezone.now(),
        )
        other_sub = Subscription.objects.create(
            user=other_user, plan=self.plan, status=Subscription.Status.PENDING
        )
        with self.assertRaises(IntegrityError):
            SubscriptionPayment.objects.create(
                subscription=other_sub,
                user=other_user,
                plan=self.plan,
                amount=Decimal("10000.00"),
                expected_amount=Decimal("10000.00"),
                currency="COP",
                method=SubscriptionPayment.Method.NEQUI,
                status=SubscriptionPayment.Status.APPROVED,
                source=SubscriptionPayment.Source.ADMIN_MANUAL,
                created_by=self.admin,
                approved_at=timezone.now(),
                approved_by=self.admin,
                period_start=date(2026, 12, 10),
                period_end=date(2027, 1, 9),
                anchor_day_after=10,
                bootstrap_key="d01:same-key",
            )

    def test_create_subscription_event(self):
        self.subscription = self.make_subscription()
        event = SubscriptionEvent.objects.create(
            subscription=self.subscription,
            actor=self.admin,
            actor_type=SubscriptionEvent.ActorType.ADMIN,
            event_type=SubscriptionEvent.EventType.SUBSCRIPTION_CREATED,
            message="Suscripción creada.",
            metadata={"source": "test"},
        )
        self.assertEqual(event.event_type, "subscription_created")
        self.assertEqual(event.metadata["source"], "test")

    def test_create_subscription_extension(self):
        self.subscription = self.make_subscription(
            status=Subscription.Status.ACTIVE,
            coverage_start=date(2026, 12, 1),
            coverage_end=date(2026, 12, 31),
        )
        ext = SubscriptionExtension.objects.create(
            subscription=self.subscription,
            days_delta=10,
            previous_start=date(2026, 12, 1),
            previous_end=date(2026, 12, 31),
            new_start=date(2026, 12, 1),
            new_end=date(2027, 1, 10),
            previous_anchor_day=31,
            new_anchor_day=10,
            reason="Extensión manual aprobada por soporte.",
            created_by=self.admin,
        )
        self.assertEqual(ext.days_delta, 10)

    def test_extension_invalid_delta_zero(self):
        self.subscription = self.make_subscription(
            status=Subscription.Status.ACTIVE,
            coverage_start=date(2026, 12, 1),
            coverage_end=date(2026, 12, 31),
        )
        with self.assertRaises(IntegrityError):
            SubscriptionExtension.objects.create(
                subscription=self.subscription,
                days_delta=0,
                previous_start=date(2026, 12, 1),
                previous_end=date(2026, 12, 31),
                new_start=date(2026, 12, 1),
                new_end=date(2026, 12, 31),
                previous_anchor_day=31,
                new_anchor_day=31,
                reason="Intento inválido.",
                created_by=self.admin,
            )

    def test_subscription_configuration_singleton(self):
        SubscriptionConfiguration.objects.create(id=1)
        with self.assertRaises(IntegrityError):
            SubscriptionConfiguration.objects.create(id=2)

    def test_subscription_configuration_is_configured_property(self):
        cfg = SubscriptionConfiguration.objects.create(
            id=1,
            nequi_number="3001234567",
            nequi_holder_name="FinanzasPro",
            cash_instructions="Pagar en oficina",
        )
        self.assertTrue(cfg.is_configured)


class PasswordResetTokenModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="user2@example.com",
            password="SafePass123!",
            full_name="Usuario Dos",
            terms_accepted_at=timezone.now(),
        )

    def test_create_token(self):
        token = PasswordResetToken.objects.create(
            user=self.user,
            token_hash="a" * 64,
            purpose=PasswordResetToken.Purpose.PASSWORD_RESET,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        self.assertEqual(token.purpose, "password_reset")
        self.assertIsNone(token.used_at)

    def test_token_hash_must_be_unique(self):
        PasswordResetToken.objects.create(
            user=self.user,
            token_hash="b" * 64,
            purpose=PasswordResetToken.Purpose.PASSWORD_RESET,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        with self.assertRaises(IntegrityError):
            PasswordResetToken.objects.create(
                user=self.user,
                token_hash="b" * 64,
                purpose=PasswordResetToken.Purpose.INVITATION,
                expires_at=timezone.now() + timedelta(hours=24),
            )

    def test_only_one_active_token_per_user(self):
        PasswordResetToken.objects.create(
            user=self.user,
            token_hash="c" * 64,
            purpose=PasswordResetToken.Purpose.PASSWORD_RESET,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        with self.assertRaises(IntegrityError):
            PasswordResetToken.objects.create(
                user=self.user,
                token_hash="d" * 64,
                purpose=PasswordResetToken.Purpose.PASSWORD_RESET,
                expires_at=timezone.now() + timedelta(hours=24),
            )


class AdminAuditLogModelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            email="auditadmin@example.com",
            password="AdminPass123!",
            full_name="Admin Audit",
        )

    def test_create_audit_log(self):
        log = AdminAuditLog.objects.create(
            actor=self.admin,
            action=AdminAuditLog.Action.PRICE_CHANGED,
            target_type=AdminAuditLog.TargetType.PLAN,
            target_id="plan-1",
            reason="Ajuste de precio",
            before={"amount": "10000.00"},
            after={"amount": "12000.00"},
        )
        self.assertEqual(log.action, "price_changed")
        self.assertEqual(log.before["amount"], "10000.00")
