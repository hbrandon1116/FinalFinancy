from datetime import date
from unittest import mock

from rest_framework.test import APITestCase

from apps.common.tests.helpers import auth_client, idem, make_user
from apps.movements.models import Movement

GOALS = "/api/v1/savings-goals/"
TODAY = date(2026, 11, 15)


def patch_today(value=TODAY):
    return mock.patch("apps.common.dates.business_today", return_value=value)


class SavingsGoalAPITests(APITestCase):
    def setUp(self):
        patcher = patch_today()
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user("laura@example.com")
        self.other = make_user("carlos@example.com", "Carlos Pérez")
        self.client = auth_client(self.user)

    def goal(self, name="Fondo de Emergencia", target="3000000.00", deadline="2027-02-28", client=None):
        response = (client or self.client).post(
            GOALS,
            {"name": name, "target_amount": target, "deadline": deadline, "description": "Tres meses"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def contribute(self, goal_id, amount="800000.00", client=None, **extra):
        headers, key = idem(extra.pop("key", None))
        response = (client or self.client).post(
            f"{GOALS}{goal_id}/contributions/",
            {"amount": amount, **extra},
            format="json",
            **headers,
        )
        return response

    # --- creation -----------------------------------------------------

    def test_create_returns_computed_fields_at_zero(self):
        data = self.goal()
        self.assertEqual(data["saved_amount"], "0.00")
        self.assertEqual(data["remaining_amount"], "3000000.00")
        self.assertEqual(data["progress_percent"], 0.0)
        self.assertEqual(data["status"], "in_progress")
        self.assertEqual(data["contributions_count"], 0)
        self.assertIsNone(data["archived_at"])

    def test_deadline_in_the_past_rejected_on_create_but_accepted_on_edit(self):
        past = self.client.post(
            GOALS,
            {"name": "Vieja", "target_amount": "1000.00", "deadline": "2026-11-14"},
            format="json",
        )
        self.assertEqual(past.status_code, 400)

        today_ok = self.client.post(
            GOALS,
            {"name": "Hoy", "target_amount": "1000.00", "deadline": "2026-11-15"},
            format="json",
        )
        self.assertEqual(today_ok.status_code, 201)

        edited = self.client.patch(
            f"{GOALS}{today_ok.data['id']}/", {"deadline": "2026-01-01"}, format="json"
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.data["status"], "expired")

    def test_computed_and_readonly_fields_are_rejected(self):
        for field, value in [
            ("status", "completed"),
            ("saved_amount", "10.00"),
            ("progress_percent", 50),
            ("archived_at", "2026-01-01T00:00:00Z"),
        ]:
            response = self.client.post(
                GOALS,
                {"name": "Meta X", "target_amount": "1000.00", "deadline": "2027-01-01", field: value},
                format="json",
            )
            self.assertEqual(response.status_code, 400, field)
        goal = self.goal("Meta Y")
        self.assertEqual(
            self.client.patch(f"{GOALS}{goal['id']}/", {"status": "completed"}, format="json").status_code,
            400,
        )

    def test_amount_validation(self):
        for bad in ["0", "-5", "10.001", "abc", "NaN", "Infinity", "123456789012345.00"]:
            response = self.client.post(
                GOALS,
                {"name": "Meta Z", "target_amount": bad, "deadline": "2027-01-01"},
                format="json",
            )
            self.assertEqual(response.status_code, 400, bad)

    def test_duplicate_active_name_409_but_archived_name_is_reusable(self):
        goal = self.goal("Viaje")
        dup = self.client.post(
            GOALS,
            {"name": "viaje", "target_amount": "1000.00", "deadline": "2027-01-01"},
            format="json",
        )
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.data["error"]["code"], "duplicate_resource")

        self.assertEqual(self.client.delete(f"{GOALS}{goal['id']}/").status_code, 204)
        self.goal("Viaje")  # allowed once the old one is archived

    # --- progress and status ---------------------------------------------

    def test_saved_amount_is_the_sum_of_transfers_and_updates_progress(self):
        goal = self.goal()
        self.assertEqual(self.contribute(goal["id"], "800000.00").status_code, 201)
        response = self.contribute(goal["id"], "1000000.00")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["goal"]["saved_amount"], "1800000.00")
        self.assertEqual(response.data["goal"]["remaining_amount"], "1200000.00")
        self.assertEqual(response.data["goal"]["progress_percent"], 60.0)

        detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(detail["saved_amount"], "1800000.00")
        self.assertEqual(detail["contributions_count"], 2)

    def test_over_saving_completes_and_progress_exceeds_100(self):
        goal = self.goal(target="1000000.00")
        self.contribute(goal["id"], "1500000.00")
        detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(detail["status"], "completed")
        self.assertEqual(detail["remaining_amount"], "0.00")
        self.assertEqual(detail["progress_percent"], 150.0)
        # A completed goal still accepts contributions.
        self.assertEqual(self.contribute(goal["id"], "10.00").status_code, 201)

    def test_completed_goal_never_shows_as_expired(self):
        goal = self.goal(target="1000.00", deadline="2026-11-20")
        self.contribute(goal["id"], "1000.00")
        with patch_today(date(2026, 12, 31)):
            self.assertEqual(self.client.get(f"{GOALS}{goal['id']}/").data["status"], "completed")

    def test_expired_goal_still_accepts_contributions(self):
        goal = self.goal(target="5000.00", deadline="2026-11-20")
        with patch_today(date(2026, 12, 1)):
            self.assertEqual(self.client.get(f"{GOALS}{goal['id']}/").data["status"], "expired")
            self.assertEqual(self.contribute(goal["id"], "100.00").status_code, 201)
            self.assertEqual(self.client.get(f"{GOALS}{goal['id']}/").data["status"], "expired")

    def test_lowering_target_below_saved_completes_the_goal(self):
        goal = self.goal(target="3000000.00")
        self.contribute(goal["id"], "1000000.00")
        edited = self.client.patch(f"{GOALS}{goal['id']}/", {"target_amount": "900000.00"}, format="json")
        self.assertEqual(edited.data["status"], "completed")

    def test_editing_or_deleting_a_transfer_recalculates_progress(self):
        goal = self.goal(target="1000.00")
        movement_id = self.contribute(goal["id"], "400.00").data["movement"]["id"]
        self.client.patch(f"/api/v1/movements/{movement_id}/", {"amount": "1000.00"}, format="json")
        self.assertEqual(self.client.get(f"{GOALS}{goal['id']}/").data["status"], "completed")
        self.client.delete(f"/api/v1/movements/{movement_id}/")
        after = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(after["saved_amount"], "0.00")
        self.assertEqual(after["status"], "in_progress")

    # --- archive -------------------------------------------------------

    def test_archive_keeps_history_and_blocks_writes(self):
        goal = self.goal()
        self.contribute(goal["id"], "500.00")
        self.assertEqual(self.client.delete(f"{GOALS}{goal['id']}/").status_code, 204)
        # idempotent
        self.assertEqual(self.client.delete(f"{GOALS}{goal['id']}/").status_code, 204)

        listing = self.client.get(GOALS)
        self.assertEqual(listing.data["count"], 0)
        with_archived = self.client.get(GOALS, {"include_archived": "true"})
        self.assertEqual(with_archived.data["count"], 1)

        detail = self.client.get(f"{GOALS}{goal['id']}/")
        self.assertEqual(detail.status_code, 200)
        self.assertIsNotNone(detail.data["archived_at"])

        edit = self.client.patch(f"{GOALS}{goal['id']}/", {"name": "Otro nombre"}, format="json")
        self.assertEqual(edit.status_code, 409)
        self.assertEqual(edit.data["error"]["code"], "archived_goal")
        contribution = self.contribute(goal["id"], "100.00")
        self.assertEqual(contribution.status_code, 409)
        self.assertEqual(contribution.data["error"]["code"], "archived_goal")

        history = self.client.get(f"{GOALS}{goal['id']}/contributions/")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data["count"], 1)
        self.assertEqual(
            Movement.objects.filter(savings_goal_id=goal["id"]).count(), 1
        )

    # --- list, filters and summary -----------------------------------------

    def test_list_summary_and_status_filter(self):
        a = self.goal("Meta A", "1000.00", "2027-01-01")
        b = self.goal("Meta B", "2000.00", "2026-11-15")
        c = self.goal("Meta C", "3000.00", "2027-01-01")
        self.contribute(a["id"], "1000.00")
        self.contribute(c["id"], "500.00")
        with patch_today(date(2026, 11, 20)):
            listing = self.client.get(GOALS)
            summary = listing.data["summary"]
            self.assertEqual(summary["goals_total"], 3)
            self.assertEqual(summary["goals_completed"], 1)
            self.assertEqual(summary["goals_expired"], 1)
            self.assertEqual(summary["goals_in_progress"], 1)
            self.assertEqual(summary["total_saved"], "1500.00")
            self.assertEqual(summary["total_target"], "6000.00")

            expired = self.client.get(GOALS, {"status": "expired"})
            self.assertEqual([g["id"] for g in expired.data["results"]], [b["id"]])
            self.assertEqual(self.client.get(GOALS, {"status": "nope"}).status_code, 400)

    # --- contributions ---------------------------------------------------------

    def test_contribution_is_a_category_less_transfer_with_default_description(self):
        goal = self.goal("Fondo")
        response = self.contribute(goal["id"], "800000.00", movement_date="2026-11-11")
        movement = response.data["movement"]
        self.assertEqual(movement["movement_type"], "savings_transfer")
        self.assertIsNone(movement["category"])
        self.assertEqual(movement["savings_goal"]["name"], "Fondo")
        self.assertEqual(movement["description"], "Aporte a Fondo")
        self.assertEqual(movement["movement_date"], "2026-11-11")

    def test_contribution_requires_a_valid_idempotency_key(self):
        goal = self.goal()
        missing = self.client.post(f"{GOALS}{goal['id']}/contributions/", {"amount": "10.00"}, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.data["error"]["code"], "idempotency_key_required")
        invalid = self.client.post(
            f"{GOALS}{goal['id']}/contributions/",
            {"amount": "10.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="no-es-uuid",
        )
        self.assertEqual(invalid.data["error"]["code"], "invalid_idempotency_key")

    def test_contribution_amount_must_be_positive(self):
        goal = self.goal()
        self.assertEqual(self.contribute(goal["id"], "0").status_code, 400)
        self.assertEqual(self.contribute(goal["id"], "-1").status_code, 400)

    def test_contributions_history_filters_and_ordering(self):
        goal = self.goal()
        self.contribute(goal["id"], "100.00", movement_date="2026-11-01")
        self.contribute(goal["id"], "200.00", movement_date="2026-11-10")
        history = self.client.get(f"{GOALS}{goal['id']}/contributions/")
        self.assertEqual([m["amount"] for m in history.data["results"]], ["200.00", "100.00"])
        ranged = self.client.get(f"{GOALS}{goal['id']}/contributions/", {"date_from": "2026-11-05"})
        self.assertEqual(ranged.data["count"], 1)

    # --- isolation -------------------------------------------------------------

    def test_other_users_goals_are_404_everywhere(self):
        foreign = self.goal("Ajena", client=auth_client(self.other))
        url = f"{GOALS}{foreign['id']}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"name": "Mía ya"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertEqual(self.client.get(url + "contributions/").status_code, 404)
        self.assertEqual(self.contribute(foreign["id"]).status_code, 404)
        self.assertEqual(self.client.get(GOALS).data["count"], 0)
