import json
import os
from datetime import date
from decimal import Decimal
from io import StringIO
from tempfile import NamedTemporaryFile
from unittest.mock import patch

from django.core.management import call_command
from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from apps.subscriptions.models import Subscription, SubscriptionEvent, SubscriptionPayment, SubscriptionPlan
from apps.subscriptions.services.bootstrap import bootstrap_d01
from apps.users.models import User


class CommandTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='admin@example.com', full_name='Admin User', password='AdminPass123!')
        self.user = User.objects.create_user(email='user@example.com', full_name='Normal User', password='UserPass123!')
        self.other = User.objects.create_user(email='other@example.com', full_name='Other User', password='UserPass123!')
        self.plan = SubscriptionPlan.objects.create(amount=Decimal('10000.00'), currency='COP', effective_from=date(2026,1,1), is_active=True, created_by=self.admin)

        db = settings.DATABASES['default']
        self.db_target = db.get('TEST', {}).get('NAME') or db.get('NAME')
        self._env_patch = patch.dict(os.environ, {'ALLOW_SUBSCRIPTION_MUTATION_COMMANDS': 'yes'})
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()

    def test_expire_subscriptions_dry_run_does_not_modify(self):
        sub = Subscription.objects.create(user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE, coverage_start=date(2026,1,1), coverage_end=date(2026,1,31), billing_anchor_day=1)
        out = StringIO()
        call_command('expire_subscriptions', '--dry-run', stdout=out)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        self.assertIn('DRY-RUN', out.getvalue())

    def test_expire_subscriptions_apply(self):
        sub = Subscription.objects.create(user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE, coverage_start=date(2026,1,1), coverage_end=date(2026,1,31), billing_anchor_day=1)
        out = StringIO()
        call_command('expire_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=out)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.EXPIRED)

    def test_backfill_dry_run_no_create(self):
        out = StringIO()
        call_command('backfill_subscriptions', '--dry-run', stdout=out)
        self.assertEqual(Subscription.objects.count(), 0)
        self.assertIn('missing_subscriptions=3', out.getvalue())  # admin + 2 users

    def test_backfill_apply_idempotent(self):
        call_command('backfill_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=StringIO())
        call_command('backfill_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=StringIO())
        self.assertEqual(Subscription.objects.count(), 3)
        self.assertEqual(Subscription.objects.filter(status=Subscription.Status.PENDING).count(), 3)

    def test_bootstrap_d01_dry_run(self):
        manifest = {
            'activation_date': '2026-04-10',
            'actor_email': 'admin@example.com',
            'accounts': [
                {'user_id': str(self.user.id), 'email': self.user.email, 'method': 'nequi', 'reference': 'N1'},
                {'user_id': str(self.other.id), 'email': self.other.email, 'method': 'cash', 'reference': ''},
            ],
        }
        result = bootstrap_d01(manifest=manifest, apply=False, confirm_real_payment=False)
        self.assertEqual(len(result['accounts']), 2)
        self.assertEqual(SubscriptionPayment.objects.count(), 0)

    def test_bootstrap_d01_apply_is_atomic_and_idempotent(self):
        manifest = {
            'activation_date': '2026-04-10',
            'actor_email': 'admin@example.com',
            'accounts': [
                {'user_id': str(self.user.id), 'email': self.user.email, 'method': 'nequi', 'reference': 'N1'},
                {'user_id': str(self.other.id), 'email': self.other.email, 'method': 'cash', 'reference': ''},
            ],
        }
        r1 = bootstrap_d01(manifest=manifest, apply=True, confirm_real_payment=True)
        r2 = bootstrap_d01(manifest=manifest, apply=True, confirm_real_payment=True)
        self.assertEqual(SubscriptionPayment.objects.filter(status=SubscriptionPayment.Status.APPROVED).count(), 2)
        self.assertEqual(SubscriptionPayment.objects.filter(bootstrap_key__startswith='d01:').count(), 2)
        subs = Subscription.objects.filter(status=Subscription.Status.ACTIVE)
        self.assertEqual(subs.count(), 2)
        for s in subs:
            self.assertEqual(s.coverage_start, date(2026,4,10))
            self.assertEqual(s.coverage_end, date(2026,5,9))

    def test_bootstrap_d01_refuses_missing_real_payment_confirmation(self):
        manifest = {
            'activation_date': '2026-04-10',
            'actor_email': 'admin@example.com',
            'accounts': [
                {'user_id': str(self.user.id), 'email': self.user.email, 'method': 'nequi'},
                {'user_id': str(self.other.id), 'email': self.other.email, 'method': 'cash'},
            ],
        }
        with self.assertRaises(ValueError):
            bootstrap_d01(manifest=manifest, apply=True, confirm_real_payment=False)

    def test_reconcile_dry_run(self):
        Subscription.objects.create(user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE, coverage_start=date(2026,1,1), coverage_end=date(2026,1,31), billing_anchor_day=1)
        out = StringIO()
        call_command('reconcile_subscriptions', '--dry-run', stdout=out)
        self.assertIn('DRY-RUN', out.getvalue())

    def test_reconcile_does_not_overwrite_valid_extension(self):
        # Base payment coverage would be 2026-04-10..2026-05-09, extension moves end to 2026-05-14
        sub = Subscription.objects.create(
            user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE,
            coverage_start=date(2026,4,10), coverage_end=date(2026,5,14), billing_anchor_day=14,
        )
        from apps.subscriptions.models import SubscriptionExtension, SubscriptionPayment
        SubscriptionPayment.objects.create(
            subscription=sub, user=self.user, plan=self.plan,
            amount=Decimal('10000.00'), expected_amount=Decimal('10000.00'), currency='COP',
            method=SubscriptionPayment.Method.CASH, status=SubscriptionPayment.Status.APPROVED,
            source=SubscriptionPayment.Source.ADMIN_MANUAL,
            period_start=date(2026,4,10), period_end=date(2026,5,9), anchor_day_after=10,
            approved_at=timezone.now(), created_by=self.admin,
        )
        SubscriptionExtension.objects.create(
            subscription=sub, granted_by=self.admin, days=5,
            previous_coverage_start=date(2026,4,10), previous_coverage_end=date(2026,5,9),
            new_coverage_start=date(2026,4,10), new_coverage_end=date(2026,5,14),
            reason='Compensaci?n',
        )
        out = StringIO()
        call_command('reconcile_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=out)
        sub.refresh_from_db()
        self.assertEqual(sub.coverage_end, date(2026,5,14))
        self.assertIn('manual', out.getvalue().lower())


    def test_reconcile_inconsistent_extension_chain_is_manual(self):
        sub = Subscription.objects.create(
            user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE,
            coverage_start=date(2026,4,10), coverage_end=date(2026,5,20), billing_anchor_day=20,
        )
        from apps.subscriptions.models import SubscriptionExtension, SubscriptionPayment
        SubscriptionPayment.objects.create(
            subscription=sub, user=self.user, plan=self.plan,
            amount=Decimal('10000.00'), expected_amount=Decimal('10000.00'), currency='COP',
            method=SubscriptionPayment.Method.CASH, status=SubscriptionPayment.Status.APPROVED,
            source=SubscriptionPayment.Source.ADMIN_MANUAL,
            period_start=date(2026,4,10), period_end=date(2026,5,9), anchor_day_after=10,
            approved_at=timezone.now(), created_by=self.admin,
        )
        SubscriptionExtension.objects.create(
            subscription=sub, granted_by=self.admin, days=5,
            previous_coverage_start=date(2026,4,10), previous_coverage_end=date(2026,5,10),
            new_coverage_start=date(2026,4,10), new_coverage_end=date(2026,5,20),
            reason='Cadena rota',
        )
        out = StringIO()
        call_command('reconcile_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=out)
        sub.refresh_from_db()
        self.assertEqual(sub.coverage_end, date(2026,5,20))
        self.assertIn('manual', out.getvalue().lower())

    def test_reconcile_does_not_reactivate_suspended(self):
        sub = Subscription.objects.create(
            user=self.user, plan=self.plan, status=Subscription.Status.SUSPENDED,
            coverage_start=date(2026,1,1), coverage_end=date(2026,12,31), billing_anchor_day=1,
            suspended_at=timezone.now(),
        )
        out = StringIO()
        call_command('reconcile_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=out)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.SUSPENDED)

    def test_bootstrap_partial_state_refused(self):
        manifest = {
            'activation_date': '2026-04-10',
            'actor_email': 'admin@example.com',
            'accounts': [
                {'user_id': str(self.user.id), 'email': self.user.email, 'method': 'nequi', 'reference': 'N1'},
                {'user_id': str(self.other.id), 'email': self.other.email, 'method': 'cash', 'reference': ''},
            ],
        }
        sub = Subscription.objects.create(user=self.user, plan=self.plan, status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,10), coverage_end=date(2026,5,9), billing_anchor_day=10)
        SubscriptionPayment.objects.create(
            subscription=sub, user=self.user, plan=self.plan,
            amount=Decimal('10000.00'), expected_amount=Decimal('10000.00'), currency='COP',
            method=SubscriptionPayment.Method.NEQUI, status=SubscriptionPayment.Status.APPROVED,
            source=SubscriptionPayment.Source.ADMIN_MANUAL,
            period_start=date(2026,4,10), period_end=date(2026,5,9), anchor_day_after=10,
            approved_at=timezone.now(), created_by=self.admin, bootstrap_key=f'd01:{self.user.id}'
        )
        with self.assertRaises(ValueError):
            bootstrap_d01(manifest=manifest, apply=True, confirm_real_payment=True)


    def test_apply_requires_confirm_target(self):
        from django.core.management.base import CommandError
        with patch.dict(os.environ, {'ALLOW_SUBSCRIPTION_MUTATION_COMMANDS': 'yes'}):
            with self.assertRaises(CommandError):
                call_command('expire_subscriptions', '--apply', stdout=StringIO())

    def test_apply_requires_authorized_env(self):
        from django.core.management.base import CommandError
        with patch.dict(os.environ, {'ALLOW_SUBSCRIPTION_MUTATION_COMMANDS': 'no'}):
            with self.assertRaises(CommandError):
                call_command('expire_subscriptions', '--apply', '--confirm-target', self.db_target, stdout=StringIO())
