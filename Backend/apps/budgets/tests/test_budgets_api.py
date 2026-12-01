from datetime import date
from unittest import mock

from rest_framework.test import APITestCase

from apps.common.tests.helpers import auth_client, category, idem, make_user

URL = "/api/v1/budgets/"
TODAY = date(2026, 11, 15)


class BudgetAPITests(APITestCase):
    def setUp(self):
        patcher = mock.patch("apps.common.dates.business_today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user("laura@example.com")
        self.other = make_user("carlos@example.com", "Carlos Pérez")
        self.client = auth_client(self.user)
        self.food = category(self.user, "Alimentación")
        self.transport = category(self.user, "Transporte")
        self.salary = category(self.user, "Salario", "income")

    def budget(self, cat=None, limit="300000.00", period="2026-11", client=None):
        return (client or self.client).post(
            URL,
            {"category_id": str((cat or self.food).id), "period": period, "limit_amount": limit},
            format="json",
        )

    def spend(self, amount, cat=None, day="2026-11-10"):
        response = self.client.post(
            "/api/v1/movements/",
            {
                "movement_type": "expense",
                "amount": amount,
                "description": "Gasto",
                "movement_date": day,
                "category_id": str((cat or self.food).id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 201, response.data)

    def get_budget(self, budget_id):
        return self.client.get(f"{URL}{budget_id}/").data

    def test_create_and_resource_shape(self):
        response = self.budget()
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertEqual(data["period"], "2026-11")
        self.assertEqual(data["category"]["name"], "Alimentación")
        self.assertEqual(data["limit_amount"], "300000.00")
        self.assertEqual(data["spent_amount"], "0.00")
        self.assertEqual(data["remaining_amount"], "300000.00")
        self.assertEqual(data["exceeded_amount"], "0.00")
        self.assertEqual(data["usage_percent"], 0.0)
        self.assertEqual(data["status"], "normal")

    def test_validations(self):
        self.assertEqual(self.budget(cat=self.salary).status_code, 400)  # income category
        self.assertEqual(self.budget(limit="0").status_code, 400)
        self.assertEqual(self.budget(period="2026-13").status_code, 400)
        self.assertEqual(self.budget(period="noviembre").status_code, 400)
        foreign = self.budget(cat=category(self.other, "Alimentación"))
        self.assertEqual(foreign.status_code, 404)

    def test_duplicate_category_and_period_is_409(self):
        self.budget()
        duplicate = self.budget()
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(duplicate.data["error"]["code"], "duplicate_resource")
        self.assertEqual(self.budget(period="2026-12").status_code, 201)

    def test_spent_only_counts_expenses_of_that_category_and_month(self):
        budget = self.budget().data
        self.spend("181500.00")
        self.spend("20000.00", cat=self.transport)  # other category
        self.spend("99999.00", day="2026-10-31")  # previous month
        self.spend("5000.00", day="2026-12-01")  # next month
        data = self.get_budget(budget["id"])
        self.assertEqual(data["spent_amount"], "181500.00")
        self.assertEqual(data["remaining_amount"], "118500.00")
        self.assertEqual(data["usage_percent"], 60.5)
        self.assertEqual(data["status"], "normal")

    def test_status_thresholds_are_exact_at_80_and_100(self):
        budget = self.budget(limit="1000.00").data
        self.spend("799.99")
        self.assertEqual(self.get_budget(budget["id"])["status"], "normal")  # 79.999 % shows 80.00
        self.assertEqual(self.get_budget(budget["id"])["usage_percent"], 80.0)
        self.spend("0.01")
        self.assertEqual(self.get_budget(budget["id"])["status"], "warning")  # exactly 80 %
        self.spend("200.00")
        at_100 = self.get_budget(budget["id"])
        self.assertEqual(at_100["usage_percent"], 100.0)
        self.assertEqual(at_100["status"], "warning")  # 100 % is warning, not exceeded
        self.spend("0.01")
        over = self.get_budget(budget["id"])
        self.assertEqual(over["status"], "exceeded")
        self.assertEqual(over["exceeded_amount"], "0.01")
        self.assertEqual(over["remaining_amount"], "0.00")

    def test_savings_contribution_never_changes_any_budget(self):
        budget = self.budget().data
        self.spend("100000.00")
        before = self.get_budget(budget["id"])
        goal = self.client.post(
            "/api/v1/savings-goals/",
            {"name": "Fondo", "target_amount": "5000000.00", "deadline": "2027-06-01"},
            format="json",
        ).data
        contribution = self.client.post(
            f"/api/v1/savings-goals/{goal['id']}/contributions/",
            {"amount": "1000000.00", "movement_date": "2026-11-10"},
            format="json",
            **idem()[0],
        )
        self.assertEqual(contribution.status_code, 201)
        after = self.get_budget(budget["id"])
        self.assertEqual(after["spent_amount"], before["spent_amount"])
        self.assertEqual(after["status"], before["status"])
        summary = self.client.get(URL, {"period": "2026-11"}).data["summary"]
        self.assertEqual(summary["spent_total"], "100000.00")

    def test_list_summary_ignores_unbudgeted_categories(self):
        self.budget(self.food, "300000.00")
        self.budget(self.transport, "230000.00")
        self.spend("181500.00", self.food)
        self.spend("500000.00", category(self.user, "Vivienda"))  # no budget
        response = self.client.get(URL, {"period": "2026-11"})
        summary = response.data["summary"]
        self.assertEqual(summary["period"], "2026-11")
        self.assertEqual(summary["budgeted_total"], "530000.00")
        self.assertEqual(summary["spent_total"], "181500.00")
        self.assertEqual(summary["remaining_total"], "348500.00")
        self.assertEqual(summary["exceeded_total"], "0.00")
        self.assertEqual(summary["usage_percent"], 34.25)
        self.assertEqual(summary["budgets_count"], 2)

    def test_summary_without_budgets_does_not_divide_by_zero(self):
        summary = self.client.get(URL).data["summary"]
        self.assertEqual(summary["usage_percent"], 0.0)
        self.assertEqual(summary["budgeted_total"], "0.00")
        self.assertEqual(summary["budgets_count"], 0)

    def test_default_period_is_the_current_business_month(self):
        self.budget(period="2026-11")
        self.budget(self.transport, period="2026-10")
        response = self.client.get(URL)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["summary"]["period"], "2026-11")
        self.assertEqual(self.client.get(URL, {"period": "xx"}).status_code, 400)

    def test_category_filter(self):
        self.budget(self.food)
        self.budget(self.transport)
        response = self.client.get(URL, {"category": str(self.food.id)})
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(self.client.get(URL, {"category": "nope"}).status_code, 400)

    def test_patch_limit_period_but_not_category(self):
        budget = self.budget().data
        url = f"{URL}{budget['id']}/"
        self.assertEqual(self.client.patch(url, {"limit_amount": "100.00"}, format="json").data["limit_amount"], "100.00")
        moved = self.client.patch(url, {"period": "2026-12"}, format="json")
        self.assertEqual(moved.data["period"], "2026-12")
        self.assertEqual(
            self.client.patch(url, {"category_id": str(self.transport.id)}, format="json").status_code, 400
        )
        self.assertEqual(self.client.patch(url, {}, format="json").status_code, 400)

    def test_patch_to_an_occupied_period_is_409(self):
        self.budget(period="2026-11")
        other_month = self.budget(period="2026-12").data
        response = self.client.patch(f"{URL}{other_month['id']}/", {"period": "2026-11"}, format="json")
        self.assertEqual(response.status_code, 409)

    def test_delete_keeps_movements(self):
        budget = self.budget().data
        self.spend("1000.00")
        self.assertEqual(self.client.delete(f"{URL}{budget['id']}/").status_code, 204)
        self.assertEqual(self.client.get("/api/v1/movements/").data["count"], 1)

    def test_category_with_budget_cannot_be_deleted(self):
        self.budget()
        response = self.client.delete(f"/api/v1/categories/{self.food.id}/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "resource_in_use")

    def test_other_users_budget_is_404(self):
        foreign = self.budget(
            cat=category(self.other, "Alimentación"), client=auth_client(self.other)
        ).data
        url = f"{URL}{foreign['id']}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"limit_amount": "1.00"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
