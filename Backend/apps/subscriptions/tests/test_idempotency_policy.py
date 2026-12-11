from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.common.idempotency import _expires_at_for_operation, _find_record, purge_expired_records
from apps.common.models import IdempotencyRecord
from apps.users.models import User


class IdempotencyRetentionPolicyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email='ret@example.com', full_name='Ret User', password='UserPass123!')
        self.admin = User.objects.create_superuser(email='retadmin@example.com', full_name='Ret Admin', password='AdminPass123!')
        self.plan = SubscriptionPlan.objects.create(amount=Decimal('10000.00'), currency='COP', created_by=self.admin)


    def test_extension_ttl_is_none(self):
        now = timezone.now()
        self.assertIsNone(_expires_at_for_operation(IdempotencyRecord.OPERATION_SUBSCRIPTION_EXTENSION, now))

    def test_subscription_payment_ttl_is_365_days(self):
        now = timezone.now()
        exp = _expires_at_for_operation(IdempotencyRecord.OPERATION_SUBSCRIPTION_REPORT_PAYMENT, now)
        self.assertEqual(exp, now + timedelta(days=365))
        exp2 = _expires_at_for_operation(IdempotencyRecord.OPERATION_SUBSCRIPTION_ADMIN_PAYMENT, now)
        self.assertEqual(exp2, now + timedelta(days=365))

    def test_movement_ttl_is_24_hours(self):
        now = timezone.now()
        exp = _expires_at_for_operation(IdempotencyRecord.OPERATION_INCOME_EXPENSE, now)
        self.assertEqual(exp, now + timedelta(hours=24))

    def test_find_record_keeps_permanent_record(self):
        now = timezone.now()
        rec = IdempotencyRecord.objects.create(
            user=self.user,
            idempotency_key='11111111-1111-1111-1111-111111111111',
            operation=IdempotencyRecord.OPERATION_SUBSCRIPTION_EXTENSION,
            request_fingerprint='a' * 64,
            response_status=201,
            response_body={'ok': True},
            expires_at=None,
        )
        found = _find_record(self.user, rec.idempotency_key)
        self.assertIsNotNone(found)
        self.assertEqual(found.id, rec.id)

    def test_purge_keeps_permanent_and_deletes_expired(self):
        now = timezone.now()
        permanent = IdempotencyRecord.objects.create(
            user=self.user,
            idempotency_key='22222222-2222-2222-2222-222222222222',
            operation=IdempotencyRecord.OPERATION_SUBSCRIPTION_EXTENSION,
            request_fingerprint='b' * 64,
            response_status=201,
            response_body={'ok': True},
            expires_at=None,
        )
        expired = IdempotencyRecord.objects.create(
            user=self.user,
            idempotency_key='33333333-3333-3333-3333-333333333333',
            operation=IdempotencyRecord.OPERATION_INCOME_EXPENSE,
            request_fingerprint='c' * 64,
            response_status=201,
            response_body={'ok': True},
            expires_at=now - timedelta(hours=1),
        )
        live = IdempotencyRecord.objects.create(
            user=self.user,
            idempotency_key='44444444-4444-4444-4444-444444444444',
            operation=IdempotencyRecord.OPERATION_INCOME_EXPENSE,
            request_fingerprint='d' * 64,
            response_status=201,
            response_body={'ok': True},
            expires_at=now + timedelta(hours=1),
        )
        deleted = purge_expired_records()
        self.assertEqual(deleted, 1)
        self.assertTrue(IdempotencyRecord.objects.filter(pk=permanent.pk).exists())
        self.assertFalse(IdempotencyRecord.objects.filter(pk=expired.pk).exists())
        self.assertTrue(IdempotencyRecord.objects.filter(pk=live.pk).exists())
