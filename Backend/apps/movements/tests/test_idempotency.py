import threading
import uuid
from datetime import timedelta
from unittest import mock

from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.common import idempotency
from apps.common.models import IdempotencyRecord
from apps.common.tests.helpers import auth_client, category, make_user
from apps.movements.models import Movement

URL = "/api/v1/movements/"


def payload(cat, amount="100.00", description="Café"):
    return {
        "movement_type": "expense",
        "amount": amount,
        "description": description,
        "category_id": str(cat.id),
    }


class IdempotencyTests(APITestCase):
    def setUp(self):
        self.user = make_user()
        self.client = auth_client(self.user)
        self.cat = category(self.user, "Alimentación")
        self.key = str(uuid.uuid4())

    def post(self, body, key=None, client=None):
        return (client or self.client).post(
            URL, body, format="json", HTTP_IDEMPOTENCY_KEY=key or self.key
        )

    def test_missing_and_malformed_key(self):
        missing = self.client.post(URL, payload(self.cat), format="json")
        self.assertEqual((missing.status_code, missing.data["error"]["code"]), (400, "idempotency_key_required"))
        bad = self.post(payload(self.cat), key="123")
        self.assertEqual((bad.status_code, bad.data["error"]["code"]), (400, "invalid_idempotency_key"))
        self.assertEqual(Movement.objects.count(), 0)

    def test_same_key_same_payload_replays_without_a_second_movement(self):
        first = self.post(payload(self.cat))
        second = self.post(payload(self.cat))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(first.data, second.data)
        self.assertEqual(Movement.objects.count(), 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)

    def test_replay_survives_edits_and_deletion_within_the_window(self):
        first = self.post(payload(self.cat))
        self.client.delete(f"{URL}{first.data['id']}/")
        replay = self.post(payload(self.cat))
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.data["id"], first.data["id"])
        self.assertEqual(Movement.objects.count(), 0)

    def test_same_key_with_other_payload_is_a_conflict(self):
        self.post(payload(self.cat))
        conflict = self.post(payload(self.cat, amount="999.00"))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.data["error"]["code"], "idempotency_conflict")
        self.assertEqual(Movement.objects.count(), 1)

    def test_same_key_on_another_operation_is_a_conflict(self):
        goal = self.client.post(
            "/api/v1/savings-goals/",
            {"name": "Fondo", "target_amount": "1000.00", "deadline": "2099-01-01"},
            format="json",
        ).data
        self.post(payload(self.cat))
        response = self.client.post(
            f"/api/v1/savings-goals/{goal['id']}/contributions/",
            {"amount": "100.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY=self.key,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "idempotency_conflict")

    def test_contribution_retry_is_replayed(self):
        goal = self.client.post(
            "/api/v1/savings-goals/",
            {"name": "Fondo", "target_amount": "1000.00", "deadline": "2099-01-01"},
            format="json",
        ).data
        url = f"/api/v1/savings-goals/{goal['id']}/contributions/"
        body = {"amount": "100.00", "movement_date": "2026-11-11"}
        first = self.client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=self.key)
        second = self.client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=self.key)
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(first.data, second.data)
        self.assertEqual(Movement.objects.filter(movement_type="savings_transfer").count(), 1)

    def test_keys_are_isolated_per_user(self):
        other = make_user("carlos@example.com", "Carlos Pérez")
        mine = self.post(payload(self.cat))
        theirs = self.post(
            payload(category(other, "Alimentación")), client=auth_client(other)
        )
        self.assertEqual(mine.status_code, 201)
        self.assertEqual(theirs.status_code, 201)
        self.assertEqual(Movement.objects.count(), 2)

    def test_validation_errors_are_not_stored_so_the_client_can_correct(self):
        bad = self.post(payload(self.cat, amount="-5"))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(IdempotencyRecord.objects.count(), 0)
        fixed = self.post(payload(self.cat, amount="5.00"))
        self.assertEqual(fixed.status_code, 201)

    def test_server_errors_roll_back_the_movement_and_the_record(self):
        self.client.raise_request_exception = False
        with mock.patch(
            "apps.movements.views.MovementSerializer", side_effect=RuntimeError("boom")
        ):
            response = self.post(payload(self.cat))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(Movement.objects.count(), 0)
        self.assertEqual(IdempotencyRecord.objects.count(), 0)
        self.assertEqual(self.post(payload(self.cat)).status_code, 201)

    def test_expired_record_allows_the_key_to_be_reused(self):
        first = self.post(payload(self.cat))
        # created_at must stay before expires_at (DB check): move both.
        IdempotencyRecord.objects.update(
            created_at=timezone.now() - timedelta(days=2),
            expires_at=timezone.now() - timedelta(minutes=1),
        )
        second = self.post(payload(self.cat))
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.data["id"], second.data["id"])
        self.assertNotIn("Idempotent-Replay", second)

    def test_purge_expired_records(self):
        self.post(payload(self.cat))
        IdempotencyRecord.objects.update(
            created_at=timezone.now() - timedelta(days=2),
            expires_at=timezone.now() - timedelta(days=1),
        )
        self.assertEqual(idempotency.purge_expired_records(), 1)

    def test_losing_a_race_replays_the_winners_response(self):
        """Simulate the loser: lookup misses, insert hits the UNIQUE index."""
        winner = self.post(payload(self.cat))
        real_find = idempotency._find_record
        calls = {"n": 0}

        def blind_first_lookup(user, key):
            calls["n"] += 1
            return None if calls["n"] == 1 else real_find(user, key)

        with mock.patch.object(idempotency, "_find_record", blind_first_lookup):
            loser = self.post(payload(self.cat))

        self.assertEqual(loser.status_code, 201)
        self.assertEqual(loser.data["id"], winner.data["id"])
        self.assertEqual(loser["Idempotent-Replay"], "true")
        self.assertEqual(Movement.objects.count(), 1)

    def test_losing_a_race_with_a_different_payload_is_a_conflict(self):
        self.post(payload(self.cat))
        real_find = idempotency._find_record
        calls = {"n": 0}

        def blind_first_lookup(user, key):
            calls["n"] += 1
            return None if calls["n"] == 1 else real_find(user, key)

        with mock.patch.object(idempotency, "_find_record", blind_first_lookup):
            loser = self.post(payload(self.cat, amount="7.00"))
        self.assertEqual(loser.status_code, 409)
        self.assertEqual(Movement.objects.count(), 1)


class ConcurrentIdempotencyTests(TransactionTestCase):
    """Two real concurrent requests with one key create at most one movement."""

    def test_two_threads_one_movement(self):
        user = make_user()
        cat = category(user, "Alimentación")
        key = str(uuid.uuid4())
        body = payload(cat)
        results = []
        barrier = threading.Barrier(2)

        def worker():
            try:
                client = auth_client(user)
                barrier.wait()
                response = client.post(URL, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
                results.append(response.status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(results, [201, 201])
        self.assertEqual(Movement.objects.count(), 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)
