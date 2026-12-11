from datetime import date, datetime
from decimal import Decimal

import threading
import unittest
from django.db import close_old_connections, connection


from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.subscriptions.models import Subscription, SubscriptionPayment, SubscriptionPlan
from apps.users.models import User


def dt(y,m,d,hh=12,mm=0):
    return timezone.make_aware(datetime(y,m,d,hh,mm))


class SubscriptionApiBase(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(email='admin@example.com', full_name='Admin User', password='AdminPass123!')
        self.user = User.objects.create_user(email='user@example.com', full_name='Normal User', password='UserPass123!')
        self.other = User.objects.create_user(email='other@example.com', full_name='Other User', password='UserPass123!')
        self.plan = SubscriptionPlan.objects.create(amount=Decimal('10000.00'), currency='COP', effective_from=date(2026,1,1), is_active=True, created_by=self.admin)
        self._idem_seq = 0

    def auth(self, user):
        self.client.force_authenticate(user=user)

    def idem(self):
        self._idem_seq += 1
        return {'HTTP_IDEMPOTENCY_KEY': f'00000000-0000-0000-0000-{self._idem_seq:012d}'}

    def sub(self, user=None, **kwargs):
        defaults = dict(user=user or self.user, plan=self.plan, status=Subscription.Status.PENDING)
        defaults.update(kwargs)
        return Subscription.objects.create(**defaults)


class UserSubscriptionApiTests(SubscriptionApiBase):
    def test_me_unauthenticated(self):
        res = self.client.get('/api/v1/subscriptions/me/')
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_no_subscription(self):
        self.auth(self.user)
        res = self.client.get('/api/v1/subscriptions/me/')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data['has_subscription'])
        self.assertFalse(res.data['access_allowed'])
        self.assertEqual(res.data['access_state'], 'subscription_missing')

    def test_me_pending_subscription(self):
        self.sub()
        self.auth(self.user)
        res = self.client.get('/api/v1/subscriptions/me/')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data['has_subscription'])
        self.assertEqual(res.data['status'], 'pending')
        self.assertFalse(res.data['access_allowed'])

    def test_report_payment_creates_pending_not_active(self):
        sub = self.sub()
        self.auth(self.user)
        res = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'ABC123'}, format='json', **self.idem())
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.PENDING)
        self.assertEqual(sub.payments.count(), 1)
        self.assertEqual(sub.payments.first().status, SubscriptionPayment.Status.PENDING)

    def test_duplicate_report_blocked(self):
        self.sub()
        self.auth(self.user)
        r1 = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'DUP1'}, format='json', **self.idem())
        self.assertEqual(r1.status_code, 201)
        r2 = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'cash'}, format='json', **self.idem())
        self.assertEqual(r2.status_code, 409)

    def test_user_cannot_see_other_user_payments(self):
        self.sub(user=self.user)
        self.sub(user=self.other)
        self.auth(self.user)
        res = self.client.get('/api/v1/subscriptions/me/payments/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, [])

    def test_user_cannot_access_admin_endpoints(self):
        sub = self.sub()
        self.auth(self.user)
        res = self.client.get('/api/v1/admin/subscriptions/')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_invalid_method_rejected(self):
        self.sub()
        self.auth(self.user)
        res = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'paypal'}, format='json', **self.idem())
        self.assertEqual(res.status_code, 400)


class SubscriptionIdempotencyApiTests(SubscriptionApiBase):
    def _idem(self, key):
        return {'HTTP_IDEMPOTENCY_KEY': key}

    def test_extension_idempotent_same_key_same_payload(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        payload = {'days': 5, 'reason': 'Compensaci?n por falla'}
        key = '11111111-1111-1111-1111-111111111111'
        r1 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        r2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.data['id'], r2.data['id'])
        sub.refresh_from_db()
        self.assertEqual(str(sub.coverage_end), '2026-05-05')
        self.assertEqual(sub.extensions.count(), 1)

    def test_extension_same_key_different_payload_conflict(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        key = '22222222-2222-2222-2222-222222222222'
        r1 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', {'days': 5, 'reason': 'Motivo uno'}, format='json', **self._idem(key))
        r2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', {'days': 6, 'reason': 'Motivo dos'}, format='json', **self._idem(key))
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 409)

    def test_extension_different_keys_create_two_extensions(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        payload = {'days': 1, 'reason': 'Misma intenci?n leg?tima diferente'}
        r1 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem('33333333-3333-3333-3333-333333333333'))
        r2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem('44444444-4444-4444-4444-444444444444'))
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        sub.refresh_from_db()
        self.assertEqual(sub.extensions.count(), 2)

    def test_extension_idempotency_record_is_permanent_and_replays_after_24h(self):
        # Approved policy: extension idempotency has no automatic expiration.
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        payload = {'days': 1, 'reason': 'Extension permanente'}
        key = '99999999-9999-9999-9999-999999999999'
        r1 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        self.assertEqual(r1.status_code, 201)
        from apps.common.models import IdempotencyRecord
        rec = IdempotencyRecord.objects.get(user=self.admin, idempotency_key=key)
        self.assertIsNone(rec.expires_at)
        # Simulate >24h passing: record must still replay (no duplicate effect).
        from django.utils import timezone
        from datetime import timedelta
        IdempotencyRecord.objects.filter(pk=rec.pk).update(created_at=timezone.now() - timedelta(hours=30))
        r2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.data['id'], r2.data['id'])
        self.assertEqual(r2.get('Idempotent-Replay'), 'true')
        sub.refresh_from_db()
        self.assertEqual(sub.extensions.count(), 1)

    def test_report_payment_idempotent_same_key(self):
        self.sub()
        self.auth(self.user)
        payload = {'method': 'nequi', 'reference': 'ABC123'}
        key = '55555555-5555-5555-5555-555555555555'
        r1 = self.client.post('/api/v1/subscriptions/me/payments/', payload, format='json', **self._idem(key))
        r2 = self.client.post('/api/v1/subscriptions/me/payments/', payload, format='json', **self._idem(key))
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.data['id'], r2.data['id'])




    def test_extension_missing_idempotency_key(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        r = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', {'days': 5, 'reason': 'Motivo v?lido'}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_extension_invalid_idempotency_key(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        r = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', {'days': 5, 'reason': 'Motivo v?lido'}, format='json', HTTP_IDEMPOTENCY_KEY='not-a-uuid')
        self.assertEqual(r.status_code, 400)

    def test_replay_header_present(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        payload = {'days': 2, 'reason': 'Replay header'}
        key = '66666666-6666-6666-6666-666666666666'
        r1 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        r2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', payload, format='json', **self._idem(key))
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r2['Idempotent-Replay'], 'true')

    def test_same_key_different_user_cannot_reuse(self):
        sub1 = self.sub(user=self.user, status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        sub2 = self.sub(user=self.other, status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        key = '77777777-7777-7777-7777-777777777777'
        self.auth(self.user)
        r1 = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'U1'}, format='json', **self._idem(key))
        self.assertEqual(r1.status_code, 201)
        # other user uses same key - different user scope, so it's a different record; should not replay user1 result
        self.auth(self.other)
        r2 = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'U2'}, format='json', **self._idem(key))
        self.assertEqual(r2.status_code, 201)
        self.assertNotEqual(r1.data['id'], r2.data['id'])

    @unittest.skipUnless(connection.vendor == 'postgresql', 'PostgreSQL required for real concurrency')
    def test_concurrent_same_key_creates_single_extension(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        payload = {'days': 3, 'reason': 'Concurrencia'}
        key = '88888888-8888-8888-8888-888888888888'
        results = []

        def call():
            close_old_connections()
            from django.test import Client
            c = Client()
            c.force_login(self.admin)
            resp = c.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', data=payload, content_type='application/json', HTTP_IDEMPOTENCY_KEY=key)
            results.append((resp.status_code, resp.content))
            close_old_connections()

        t1 = threading.Thread(target=call)
        t2 = threading.Thread(target=call)
        t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(len(results), 2)
        self.assertTrue(all(code in (201, 409) for code, _ in results))
        sub.refresh_from_db()
        self.assertEqual(sub.extensions.count(), 1)
class AdminSubscriptionApiTests(SubscriptionApiBase):
    def test_admin_can_list_subscriptions(self):
        self.sub()
        self.auth(self.admin)
        res = self.client.get('/api/v1/admin/subscriptions/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.data), 1)

    def test_admin_approve_payment(self):
        sub = self.sub()
        self.auth(self.user)
        report = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'APR1'}, format='json', **self.idem())
        self.assertEqual(report.status_code, 201)
        payment_id = report.data['id']
        self.auth(self.admin)
        res = self.client.post(f'/api/v1/admin/subscription-payments/{payment_id}/approve/', {'review_note': 'ok'}, format='json')
        self.assertEqual(res.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)
        self.assertIsNotNone(sub.coverage_end)

    def test_admin_reject_payment(self):
        sub = self.sub()
        self.auth(self.user)
        report = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'cash'}, format='json', **self.idem())
        payment_id = report.data['id']
        self.auth(self.admin)
        res = self.client.post(f'/api/v1/admin/subscription-payments/{payment_id}/reject/', {'reason': 'No se encontr? soporte'}, format='json')
        self.assertEqual(res.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.PENDING)

    def test_admin_suspend_and_reactivate(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,12,31), billing_anchor_day=1)
        self.auth(self.admin)
        res = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/suspend/', {'reason': 'Fraude confirmado', 'user_message': 'Tu acceso fue suspendido.'}, format='json')
        self.assertEqual(res.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.SUSPENDED)
        res2 = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/reactivate/', {'reason': 'Revisado'}, format='json')
        self.assertEqual(res2.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.ACTIVE)

    def test_admin_register_and_void_payment(self):
        sub = self.sub()
        self.auth(self.admin)
        reg = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/payments/', {'method': 'cash', 'note': 'pago en oficina'}, format='json', **self.idem())
        self.assertEqual(reg.status_code, 201)
        pid = reg.data['id']
        appr = self.client.post(f'/api/v1/admin/subscription-payments/{pid}/approve/', {}, format='json')
        self.assertEqual(appr.status_code, 200)
        void = self.client.post(f'/api/v1/admin/subscription-payments/{pid}/void/', {'reason': 'Registro duplicado por error'}, format='json')
        self.assertEqual(void.status_code, 200)
        sub.refresh_from_db()
        self.assertEqual(sub.status, Subscription.Status.PENDING)

    def test_admin_extension(self):
        sub = self.sub(status=Subscription.Status.ACTIVE, coverage_start=date(2026,4,1), coverage_end=date(2026,4,30), billing_anchor_day=1)
        self.auth(self.admin)
        res = self.client.post(f'/api/v1/admin/subscriptions/{sub.id}/extensions/', {'days': 5, 'reason': 'Compensaci?n'}, format='json', **self.idem())
        self.assertEqual(res.status_code, 201)
        sub.refresh_from_db()
        self.assertEqual(sub.coverage_end, date(2026,5,5))

    def test_normal_user_cannot_approve_payment(self):
        sub = self.sub()
        self.auth(self.user)
        report = self.client.post('/api/v1/subscriptions/me/payments/', {'method': 'nequi', 'reference': 'NOAP'}, format='json', **self.idem())
        pid = report.data['id']
        # user tries admin endpoint
        res = self.client.post(f'/api/v1/admin/subscription-payments/{pid}/approve/', {}, format='json')
        self.assertEqual(res.status_code, 403)
