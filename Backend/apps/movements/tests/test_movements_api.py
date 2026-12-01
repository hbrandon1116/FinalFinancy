from datetime import date
from unittest import mock

from rest_framework.test import APITestCase

from apps.common.tests.helpers import auth_client, category, idem, make_user
from apps.movements.models import Movement

URL = "/api/v1/movements/"
TODAY = date(2026, 11, 15)


class MovementAPITests(APITestCase):
    def setUp(self):
        patcher = mock.patch("apps.common.dates.business_today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user("laura@example.com")
        self.other = make_user("carlos@example.com", "Carlos Pérez")
        self.client = auth_client(self.user)
        self.food = category(self.user, "Alimentación")
        self.salary = category(self.user, "Salario", "income")

    def create(self, movement_type="expense", amount="145000.00", cat=None, client=None, **extra):
        cat = cat or (self.food if movement_type == "expense" else self.salary)
        headers, _ = idem(extra.pop("key", None))
        payload = {
            "movement_type": movement_type,
            "amount": amount,
            "description": extra.pop("description", "Supermercado Éxito"),
            "category_id": str(cat.id),
            **extra,
        }
        return (client or self.client).post(URL, payload, format="json", **headers)

    def goal_id(self, client=None):
        response = (client or self.client).post(
            "/api/v1/savings-goals/",
            {"name": "Fondo", "target_amount": "5000000.00", "deadline": "2027-06-01"},
            format="json",
        )
        return response.data["id"]

    def contribute(self, goal_id, amount="1000000.00", **extra):
        headers, _ = idem()
        return self.client.post(
            f"/api/v1/savings-goals/{goal_id}/contributions/",
            {"amount": amount, **extra},
            format="json",
            **headers,
        )

    # --- create -----------------------------------------------------------

    def test_create_expense_defaults_date_to_bogota_today(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["amount"], "145000.00")
        self.assertEqual(response.data["movement_date"], "2026-11-15")
        self.assertEqual(response.data["category"]["name"], "Alimentación")
        self.assertIsNone(response.data["savings_goal"])
        self.assertNotIn("Idempotent-Replay", response)

    def test_amount_is_serialized_with_two_decimals_without_losing_precision(self):
        response = self.create(amount="12345678901.10")
        self.assertEqual(response.data["amount"], "12345678901.10")
        self.assertEqual(self.create(amount="5").data["amount"], "5.00")

    def test_invalid_amounts_rejected(self):
        for bad in ["0", "0.00", "-1", "1.234", "abc", "NaN", "Infinity", "-Infinity", ""]:
            self.assertEqual(self.create(amount=bad).status_code, 400, bad)

    def test_description_rules(self):
        self.assertEqual(self.create(description="a").status_code, 400)
        self.assertEqual(self.create(description=" ab ").data["description"], "ab")
        self.assertEqual(self.create(description="x" * 256).status_code, 400)

    def test_category_must_match_kind_and_belong_to_user(self):
        mismatch = self.create("expense", cat=self.salary)
        self.assertEqual(mismatch.status_code, 400)
        foreign = self.create("expense", cat=category(self.other, "Alimentación"))
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(foreign.data["error"]["code"], "not_found")

    def test_savings_transfer_is_rejected_on_post_movements(self):
        goal_id = self.goal_id()
        response = self.client.post(
            URL,
            {
                "movement_type": "savings_transfer",
                "amount": "1000.00",
                "description": "Aporte",
                "category_id": str(self.food.id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("contributions", str(response.data))

        with_goal = self.create(savings_goal_id=goal_id)
        self.assertEqual(with_goal.status_code, 400)
        self.assertEqual(Movement.objects.filter(movement_type="savings_transfer").count(), 0)

    # --- list, filters and totals -------------------------------------------

    def seed(self):
        self.create("income", "2450000.00", description="Nómina", movement_date="2026-11-01")
        self.create("expense", "1120000.00", description="Arriendo", movement_date="2026-11-05")
        goal_id = self.goal_id()
        self.contribute(goal_id, "300000.00", movement_date="2026-11-11")
        self.create("expense", "50000.00", description="Cine", movement_date="2026-10-20")
        return goal_id

    def test_list_totals_cover_the_whole_filter_not_the_page(self):
        self.seed()
        response = self.client.get(URL, {"month": "2026-11", "page_size": 1})
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 1)
        totals = response.data["totals"]
        self.assertEqual(totals["income_total"], "2450000.00")
        self.assertEqual(totals["expense_total"], "1120000.00")
        self.assertEqual(totals["savings_total"], "300000.00")
        self.assertEqual(totals["net_balance"], "1330000.00")
        self.assertEqual(totals["available_money"], "1030000.00")

    def test_savings_never_enter_expense_total(self):
        before = self.client.get(URL).data["totals"]["expense_total"]
        goal_id = self.goal_id()
        self.contribute(goal_id, "999999.00")
        after = self.client.get(URL).data["totals"]
        self.assertEqual(after["expense_total"], before)
        self.assertEqual(after["savings_total"], "999999.00")

    def test_filters_search_and_ordering(self):
        goal_id = self.seed()
        by_type = self.client.get(URL, {"movement_type": "savings_transfer"})
        self.assertEqual(by_type.data["count"], 1)
        self.assertEqual(self.client.get(URL, {"savings_goal": goal_id}).data["count"], 1)
        self.assertEqual(self.client.get(URL, {"category": str(self.food.id)}).data["count"], 2)
        self.assertEqual(self.client.get(URL, {"search": "alimenta"}).data["count"], 2)
        self.assertEqual(self.client.get(URL, {"search": "nómina"}).data["count"], 1)
        ranged = self.client.get(URL, {"date_from": "2026-11-05", "date_to": "2026-11-11"})
        self.assertEqual(ranged.data["count"], 2)

        asc = self.client.get(URL, {"ordering": "amount"})
        amounts = [float(m["amount"]) for m in asc.data["results"]]
        self.assertEqual(amounts, sorted(amounts))
        default = self.client.get(URL).data["results"]
        dates_ = [m["movement_date"] for m in default]
        self.assertEqual(dates_, sorted(dates_, reverse=True))

    def test_invalid_filters_are_400(self):
        self.assertEqual(self.client.get(URL, {"month": "2026-13"}).status_code, 400)
        combined = self.client.get(URL, {"month": "2026-11", "date_from": "2026-11-01"})
        self.assertEqual(combined.status_code, 400)
        self.assertEqual(self.client.get(URL, {"movement_type": "nope"}).status_code, 400)
        self.assertEqual(self.client.get(URL, {"ordering": "user"}).status_code, 400)
        self.assertEqual(
            self.client.get(URL, {"date_from": "2026-11-10", "date_to": "2026-11-01"}).status_code,
            400,
        )

    def test_list_is_scoped_to_the_user(self):
        self.create(client=auth_client(self.other), cat=category(self.other, "Alimentación"))
        self.assertEqual(self.client.get(URL).data["count"], 0)

    # --- patch / delete -----------------------------------------------------------

    def test_patch_updates_fields_and_rejects_type_change(self):
        movement = self.create().data
        url = f"{URL}{movement['id']}/"
        ok = self.client.patch(
            url,
            {"amount": "150000.00", "description": "Super actualizado", "movement_date": "2026-11-11"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["amount"], "150000.00")
        self.assertEqual(self.client.patch(url, {"movement_type": "income"}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {}, format="json").status_code, 400)

    def test_patch_enforces_shape_by_type(self):
        expense = self.create().data
        goal_id = self.goal_id()
        url = f"{URL}{expense['id']}/"
        self.assertEqual(self.client.patch(url, {"savings_goal_id": goal_id}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"category_id": str(self.salary.id)}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"category_id": None}, format="json").status_code, 400)

        transfer = self.contribute(goal_id).data["movement"]
        turl = f"{URL}{transfer['id']}/"
        self.assertEqual(self.client.patch(turl, {"category_id": str(self.food.id)}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(turl, {"savings_goal_id": None}, format="json").status_code, 400)

    def test_transfer_can_move_to_another_active_goal_but_not_an_archived_one(self):
        first = self.goal_id()
        second = self.client.post(
            "/api/v1/savings-goals/",
            {"name": "Viaje", "target_amount": "100.00", "deadline": "2027-01-01"},
            format="json",
        ).data["id"]
        transfer = self.contribute(first, "50.00").data["movement"]
        url = f"{URL}{transfer['id']}/"
        self.assertEqual(self.client.patch(url, {"savings_goal_id": second}, format="json").status_code, 200)

        self.client.delete(f"/api/v1/savings-goals/{first}/")
        blocked = self.client.patch(url, {"savings_goal_id": first}, format="json")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["error"]["code"], "archived_goal")

    def test_delete_transfer_restores_available_money_and_progress(self):
        goal_id = self.goal_id()
        self.create("income", "1000000.00", movement_date="2026-11-02")
        movement = self.contribute(goal_id, "400000.00", movement_date="2026-11-03").data["movement"]
        mid = self.client.get(URL, {"month": "2026-11"}).data["totals"]
        self.assertEqual(mid["available_money"], "600000.00")

        self.assertEqual(self.client.delete(f"{URL}{movement['id']}/").status_code, 204)
        end = self.client.get(URL, {"month": "2026-11"}).data["totals"]
        self.assertEqual(end["available_money"], "1000000.00")
        self.assertEqual(end["expense_total"], "0.00")
        goal = self.client.get(f"/api/v1/savings-goals/{goal_id}/").data
        self.assertEqual(goal["saved_amount"], "0.00")

    def test_other_users_movement_is_404(self):
        foreign = self.create(client=auth_client(self.other), cat=category(self.other, "Alimentación")).data
        url = f"{URL}{foreign['id']}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"amount": "1.00"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertTrue(Movement.objects.filter(pk=foreign["id"]).exists())

    # --- database invariants -----------------------------------------------------------

    def test_database_rejects_a_transfer_with_a_category(self):
        from django.db import IntegrityError, transaction

        goal_id = self.goal_id()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Movement.objects.create(
                user=self.user,
                movement_type="savings_transfer",
                amount="10.00",
                description="mala",
                movement_date=TODAY,
                category=self.food,
                savings_goal_id=goal_id,
            )
