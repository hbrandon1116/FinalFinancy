from datetime import date
from decimal import Decimal
from unittest import mock

from rest_framework.test import APITestCase

from apps.common.tests.helpers import auth_client, category, idem, make_user

DASHBOARD = "/api/v1/dashboard/summary/"
REPORTS = "/api/v1/reports/overview/"
TODAY = date(2026, 11, 15)


class AnalyticsBase(APITestCase):
    today = TODAY

    def setUp(self):
        patcher = mock.patch("apps.common.dates.business_today", return_value=self.today)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user("laura@example.com")
        self.client = auth_client(self.user)

    def movement(self, movement_type, amount, cat_name, day, description="Mov"):
        kind = "income" if movement_type == "income" else "expense"
        response = self.client.post(
            "/api/v1/movements/",
            {
                "movement_type": movement_type,
                "amount": amount,
                "description": description,
                "movement_date": day,
                "category_id": str(category(self.user, cat_name, kind).id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 201, response.data)

    def contribute(self, amount, day, name="Fondo"):
        listing = self.client.get("/api/v1/savings-goals/", {"include_archived": "true"}).data["results"]
        goal = next((g for g in listing if g["name"] == name), None)
        if goal is None:
            goal = self.client.post(
                "/api/v1/savings-goals/",
                {"name": name, "target_amount": "9000000.00", "deadline": "2027-12-01"},
                format="json",
            ).data
        response = self.client.post(
            f"/api/v1/savings-goals/{goal['id']}/contributions/",
            {"amount": amount, "movement_date": day},
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 201, response.data)
        return goal

    def example_month(self):
        """The worked example of the API contract (§10.1), November 2026."""
        self.movement("income", "2450000.00", "Salario", "2026-11-01")
        self.movement("expense", "735000.00", "Vivienda", "2026-11-03")  # needs
        self.movement("expense", "294000.00", "Entretenimiento", "2026-11-08")  # wants
        # Unclassified expense: reclassify a category to NULL.
        other = category(self.user, "Otros gastos")
        self.client.patch(f"/api/v1/categories/{other.id}/", {"rule_503020_group": None}, format="json")
        self.movement("expense", "91000.00", "Otros gastos", "2026-11-09")
        self.contribute("300000.00", "2026-11-11")


class DashboardTests(AnalyticsBase):
    def test_contract_example_numbers(self):
        self.example_month()
        data = self.client.get(DASHBOARD, {"period": "2026-11"}).data

        self.assertEqual(data["period"], {"value": "2026-11", "from": "2026-11-01", "to": "2026-11-30"})
        summary = data["summary"]
        self.assertEqual(summary["income_total"], "2450000.00")
        self.assertEqual(summary["expense_total"], "1120000.00")
        self.assertEqual(summary["savings_total"], "300000.00")
        self.assertEqual(summary["net_balance"], "1330000.00")
        self.assertEqual(summary["available_money"], "1030000.00")
        self.assertEqual(summary["savings_accumulated"], "300000.00")

        rule = data["rule_503020"]
        self.assertEqual(rule["base_income"], "2450000.00")
        needs, wants, savings = rule["sections"]
        self.assertEqual((needs["key"], needs["actual_percent"], needs["actual_amount"]), ("needs", 30.0, "735000.00"))
        self.assertEqual(needs["recommended_amount"], "1225000.00")
        self.assertEqual((needs["difference_percent"], needs["difference_amount"]), (-20.0, "-490000.00"))
        self.assertEqual((wants["actual_percent"], wants["actual_amount"]), (12.0, "294000.00"))
        self.assertEqual((savings["actual_percent"], savings["actual_amount"]), (12.24, "300000.00"))
        self.assertEqual((savings["difference_percent"], savings["difference_amount"]), (-7.76, "-190000.00"))
        self.assertEqual(rule["unclassified_expense"], "91000.00")

        self.assertEqual(len(data["recent_movements"]), 5)

    def test_savings_accumulated_includes_history_and_archived_goals(self):
        self.contribute("100.00", "2026-09-01")
        self.contribute("50.00", "2026-11-02")
        goal = self.client.get("/api/v1/savings-goals/").data["results"][0]
        self.client.delete(f"/api/v1/savings-goals/{goal['id']}/")
        data = self.client.get(DASHBOARD, {"period": "2026-11"}).data["summary"]
        self.assertEqual(data["savings_total"], "50.00")
        self.assertEqual(data["savings_accumulated"], "150.00")

    def test_defaults_to_current_business_month_and_validates_params(self):
        self.assertEqual(self.client.get(DASHBOARD).data["period"]["value"], "2026-11")
        for params in [{"period": "2026-13"}, {"recent_limit": "0"}, {"recent_limit": "21"}, {"recent_limit": "x"}]:
            self.assertEqual(self.client.get(DASHBOARD, params).status_code, 400, params)
        self.example_month()
        self.assertEqual(len(self.client.get(DASHBOARD, {"recent_limit": 2}).data["recent_movements"]), 2)

    def test_budget_summary_is_included_without_period_key(self):
        food = category(self.user, "Alimentación")
        self.client.post(
            "/api/v1/budgets/",
            {"category_id": str(food.id), "period": "2026-11", "limit_amount": "300000.00"},
            format="json",
        )
        self.movement("expense", "150000.00", "Alimentación", "2026-11-04")
        budget = self.client.get(DASHBOARD).data["budget_summary"]
        self.assertNotIn("period", budget)
        self.assertEqual(budget["usage_percent"], 50.0)
        self.assertEqual(budget["budgets_count"], 1)

    def test_no_income_zeroes_percentages_but_keeps_real_amounts(self):
        self.movement("expense", "400000.00", "Vivienda", "2026-11-03")
        self.contribute("100000.00", "2026-11-04")
        rule = self.client.get(DASHBOARD).data["rule_503020"]
        self.assertEqual(rule["base_income"], "0.00")
        for section in rule["sections"]:
            self.assertEqual(section["actual_percent"], 0.0)
            self.assertEqual(section["recommended_amount"], "0.00")
            self.assertEqual(section["difference_percent"], 0.0)
        self.assertEqual(rule["sections"][0]["actual_amount"], "400000.00")
        self.assertEqual(rule["sections"][2]["actual_amount"], "100000.00")

    def test_exceeding_the_recommendation_is_positive_and_not_clipped(self):
        self.movement("income", "1000000.00", "Salario", "2026-11-01")
        self.movement("expense", "600000.00", "Vivienda", "2026-11-02")
        needs = self.client.get(DASHBOARD).data["rule_503020"]["sections"][0]
        self.assertEqual(needs["actual_percent"], 60.0)
        self.assertEqual(needs["difference_percent"], 10.0)
        self.assertEqual(needs["difference_amount"], "100000.00")

    def test_future_movements_in_the_month_are_included(self):
        self.movement("income", "100.00", "Salario", "2026-11-30")
        self.assertEqual(self.client.get(DASHBOARD).data["summary"]["income_total"], "100.00")

    def test_data_of_other_users_is_never_included(self):
        other = make_user("carlos@example.com", "Carlos Pérez")
        c = auth_client(other)
        c.post(
            "/api/v1/movements/",
            {
                "movement_type": "income",
                "amount": "999.00",
                "description": "Ajeno",
                "movement_date": "2026-11-01",
                "category_id": str(category(other, "Salario", "income").id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(self.client.get(DASHBOARD).data["summary"]["income_total"], "0.00")
        self.assertEqual(self.client.get(REPORTS).data["summary"]["income_total"], "0.00")


class ReportsTests(AnalyticsBase):
    def test_current_month_is_the_full_calendar_month_and_matches_dashboard(self):
        self.example_month()
        report = self.client.get(REPORTS).data
        dash = self.client.get(DASHBOARD, {"period": "2026-11"}).data
        self.assertEqual(report["period"]["from"], "2026-11-01")
        self.assertEqual(report["period"]["to"], "2026-11-30")  # not "today"
        self.assertEqual(report["period"]["preset"], "current_month")
        self.assertEqual(report["period"]["label"], "Mes actual")
        for key in ("income_total", "expense_total", "savings_total", "net_balance", "available_money"):
            self.assertEqual(report["summary"][key], dash["summary"][key], key)
        self.assertEqual(report["rule_503020"], dash["rule_503020"])

    def test_presets_use_calendar_months(self):
        expected = {
            "current_month": ("2026-11-01", "2026-11-30"),
            "previous_month": ("2026-10-01", "2026-10-31"),
            "last_3_months": ("2026-09-01", "2026-11-30"),
            "last_6_months": ("2026-06-01", "2026-11-30"),
            "current_year": ("2026-01-01", "2026-12-31"),
        }
        for preset, (start, end) in expected.items():
            period = self.client.get(REPORTS, {"period": preset}).data["period"]
            self.assertEqual((period["from"], period["to"]), (start, end), preset)

    def test_invalid_ranges_are_400(self):
        self.assertEqual(self.client.get(REPORTS, {"period": "forever"}).status_code, 400)
        self.assertEqual(self.client.get(REPORTS, {"period": "custom"}).status_code, 400)
        self.assertEqual(
            self.client.get(REPORTS, {"period": "custom", "from": "2026-11-10", "to": "2026-11-01"}).status_code, 400
        )
        self.assertEqual(
            self.client.get(REPORTS, {"period": "custom", "from": "10/11/2026", "to": "2026-11-12"}).status_code, 400
        )

    def test_custom_range_is_exact_and_inclusive(self):
        self.movement("income", "100.00", "Salario", "2026-11-09")
        self.movement("income", "200.00", "Salario", "2026-11-10")
        self.movement("income", "400.00", "Salario", "2026-11-20")
        self.movement("income", "800.00", "Salario", "2026-11-21")
        data = self.client.get(REPORTS, {"period": "custom", "from": "2026-11-10", "to": "2026-11-20"}).data
        self.assertEqual(data["summary"]["income_total"], "600.00")
        self.assertEqual(len(data["monthly"]), 1)

    def test_monthly_fills_empty_months_and_evolution_accumulates_from_range_start(self):
        self.movement("income", "1000.00", "Salario", "2026-09-05")
        self.movement("expense", "400.00", "Vivienda", "2026-09-06")
        self.contribute("100.00", "2026-09-07")
        self.movement("income", "500.00", "Salario", "2026-11-05")
        data = self.client.get(REPORTS, {"period": "last_3_months"}).data
        self.assertEqual([m["period"] for m in data["monthly"]], ["2026-09", "2026-10", "2026-11"])
        october = data["monthly"][1]
        self.assertEqual((october["income_total"], october["expense_total"], october["savings_total"]), ("0.00", "0.00", "0.00"))
        evolution = data["balance_evolution"]
        self.assertEqual(evolution[0]["net_balance"], "600.00")
        self.assertEqual(evolution[0]["available_money"], "500.00")
        self.assertEqual(evolution[1]["accumulated_net_balance"], "600.00")
        self.assertEqual(evolution[2]["accumulated_net_balance"], "1100.00")
        self.assertEqual(evolution[2]["accumulated_available_money"], "1000.00")

    def test_invariants_over_a_busy_range(self):
        self.example_month()
        self.movement("expense", "123456.78", "Transporte", "2026-11-12")
        self.movement("expense", "0.01", "Salud", "2026-11-13")
        self.contribute("333.33", "2026-11-14")
        data = self.client.get(REPORTS).data
        summary = data["summary"]

        income, expense, savings = (Decimal(summary[k]) for k in ("income_total", "expense_total", "savings_total"))
        self.assertEqual(Decimal(summary["net_balance"]), income - expense)  # 8
        self.assertEqual(Decimal(summary["available_money"]), income - expense - savings)  # 7

        by_category = sum(Decimal(c["amount"]) for c in data["expenses_by_category"])
        self.assertEqual(by_category, expense)  # 9
        self.assertAlmostEqual(sum(c["percentage"] for c in data["expenses_by_category"]), 100.0, delta=0.05)

        rule = data["rule_503020"]
        needs, wants, savings_section = rule["sections"]
        classified = Decimal(needs["actual_amount"]) + Decimal(wants["actual_amount"]) + Decimal(rule["unclassified_expense"])
        self.assertEqual(classified, expense)  # 10
        self.assertEqual(Decimal(savings_section["actual_amount"]), savings)  # 11

        names = [c["category"]["name"] for c in data["expenses_by_category"]]
        self.assertNotIn("Fondo", names)  # savings are not an expense category
        amounts = [Decimal(c["amount"]) for c in data["expenses_by_category"]]
        self.assertEqual(amounts, sorted(amounts, reverse=True))

    def test_changing_a_category_group_reclassifies_history(self):
        self.movement("income", "1000.00", "Salario", "2026-11-01")
        self.movement("expense", "200.00", "Vivienda", "2026-11-02")
        before = self.client.get(REPORTS).data["rule_503020"]["sections"]
        self.assertEqual(before[0]["actual_amount"], "200.00")
        housing = category(self.user, "Vivienda")
        self.client.patch(f"/api/v1/categories/{housing.id}/", {"rule_503020_group": "wants"}, format="json")
        after = self.client.get(REPORTS).data["rule_503020"]["sections"]
        self.assertEqual((after[0]["actual_amount"], after[1]["actual_amount"]), ("0.00", "200.00"))

    def test_empty_account_returns_zeroed_structure(self):
        data = self.client.get(REPORTS, {"period": "last_6_months"}).data
        self.assertEqual(len(data["monthly"]), 6)
        self.assertEqual(data["expenses_by_category"], [])
        self.assertEqual(data["summary"]["available_money"], "0.00")

    def test_requires_authentication(self):
        from rest_framework.test import APIClient

        self.assertEqual(APIClient().get(REPORTS).status_code, 401)
        self.assertEqual(APIClient().get(DASHBOARD).status_code, 401)


class BogotaBusinessDateTests(APITestCase):
    def test_default_movement_date_uses_bogota_not_utc(self):
        from datetime import datetime, timezone as tz

        user = make_user()
        client = auth_client(user)
        # 03:00 UTC on Dec 1st is still Nov 30th, 22:00 in Bogotá.
        fixed = datetime(2026, 12, 1, 3, 0, tzinfo=tz.utc)
        with mock.patch("django.utils.timezone.now", return_value=fixed):
            from apps.common import dates

            self.assertEqual(dates.business_today(), date(2026, 11, 30))
            response = client.post(
                "/api/v1/movements/",
                {
                    "movement_type": "income",
                    "amount": "10.00",
                    "description": "Hora local",
                    "category_id": str(category(user, "Salario", "income").id),
                },
                format="json",
                **idem()[0],
            )
        self.assertEqual(response.data["movement_date"], "2026-11-30")
