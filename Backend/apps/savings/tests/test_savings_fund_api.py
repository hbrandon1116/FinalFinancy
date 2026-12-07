from datetime import date
from decimal import Decimal
from unittest import mock

from django.db import IntegrityError, transaction
from rest_framework.test import APIClient, APITestCase

from apps.common.tests.helpers import auth_client, category, idem, make_user
from apps.movements.models import Movement
from apps.savings.models import SavingsFund, SavingsGoal

FUND = "/api/v1/savings-fund/"
CONTRIBUTIONS = "/api/v1/savings-fund/contributions/"
MOVEMENTS = "/api/v1/movements/"
GOALS = "/api/v1/savings-goals/"
DASHBOARD = "/api/v1/dashboard/summary/"
REPORTS = "/api/v1/reports/overview/"
BUDGETS = "/api/v1/budgets/"
TODAY = date(2026, 11, 15)


class SavingsFundAPITests(APITestCase):
    def setUp(self):
        patcher = mock.patch(
            "apps.common.dates.business_today", return_value=TODAY
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = make_user("laura@example.com")
        self.other = make_user("carlos@example.com", "Carlos Pérez")
        self.client = auth_client(self.user)

    # --- helpers -------------------------------------------------------

    def initialize(self, client=None):
        return (client or self.client).post(FUND, {}, format="json")

    def contribute(
        self, amount="100000.00", movement_date=None, key=None, client=None, **extra
    ):
        headers, _ = idem(key)
        payload = {"amount": amount, **extra}
        if movement_date is not None:
            payload["movement_date"] = movement_date
        return (client or self.client).post(
            CONTRIBUTIONS, payload, format="json", **headers
        )

    def income(self, amount="1000000.00", day="2026-11-01"):
        response = self.client.post(
            MOVEMENTS,
            {
                "movement_type": "income",
                "amount": amount,
                "description": "Ingreso",
                "movement_date": day,
                "category_id": str(category(self.user, "Salario", "income").id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def expense(self, amount="100000.00", day="2026-11-03", name="Alimentación"):
        response = self.client.post(
            MOVEMENTS,
            {
                "movement_type": "expense",
                "amount": amount,
                "description": "Gasto",
                "movement_date": day,
                "category_id": str(category(self.user, name).id),
            },
            format="json",
            **idem()[0],
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def goal(self, name="Viaje", target="1000000.00"):
        response = self.client.post(
            GOALS,
            {
                "name": name,
                "target_amount": target,
                "deadline": "2027-06-01",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    # --- initialization and balance -----------------------------------

    def test_get_before_initialization_returns_zeroed_fund(self):
        response = self.client.get(FUND)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            response.data,
            {
                "id": None,
                "name": "Fondo principal de ahorro",
                "initialized": False,
                "balance": "0.00",
                "total_contributed": "0.00",
                "total_withdrawn": "0.00",
                "contributions_count": 0,
                "withdrawals_count": 0,
                "last_contribution_date": None,
                "last_withdrawal_date": None,
                "last_movement_date": None,
                "created_at": None,
                "updated_at": None,
            },
        )
        self.assertFalse(SavingsFund.objects.filter(user=self.user).exists())

    def test_initialize_is_idempotent_and_one_fund_per_user(self):
        first = self.initialize()
        self.assertEqual(first.status_code, 201, first.data)
        self.assertTrue(first.data["initialized"])
        self.assertEqual(first.data["balance"], "0.00")

        second = self.initialize()
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(SavingsFund.objects.filter(user=self.user).count(), 1)

        other = self.initialize(client=auth_client(self.other))
        self.assertEqual(other.status_code, 201, other.data)
        self.assertNotEqual(other.data["id"], first.data["id"])
        self.assertEqual(SavingsFund.objects.count(), 2)

    def test_first_contribution_initializes_the_fund_lazily(self):
        self.assertFalse(SavingsFund.objects.filter(user=self.user).exists())
        response = self.contribute("250000.00")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(SavingsFund.objects.filter(user=self.user).exists())
        self.assertEqual(response.data["fund"]["balance"], "250000.00")

    # --- contribution shape and accumulation ---------------------------

    def test_contribution_is_a_category_less_savings_transfer(self):
        response = self.contribute(
            "800000.00", movement_date="2026-11-11"
        )
        self.assertEqual(response.status_code, 201, response.data)
        movement = response.data["movement"]
        self.assertEqual(movement["movement_type"], "savings_transfer")
        self.assertIsNone(movement["category"])
        self.assertIsNone(movement["savings_goal"])
        self.assertEqual(
            movement["description"], "Aporte al fondo principal de ahorro"
        )
        self.assertEqual(movement["movement_date"], "2026-11-11")
        self.assertEqual(
            movement["savings_fund"]["id"], response.data["fund"]["id"]
        )
        self.assertEqual(
            movement["savings_fund"]["name"], "Fondo principal de ahorro"
        )
        self.assertEqual(
            Movement.objects.filter(
                movement_type="savings_transfer",
                savings_goal__isnull=True,
                savings_fund_id=response.data["fund"]["id"],
                category__isnull=True,
            ).count(),
            1,
        )

    def test_balance_accumulates_and_history_is_ordered_and_filtered(self):
        first = self.contribute("100.00", movement_date="2026-11-01")
        second = self.contribute("200.00", movement_date="2026-11-10")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)

        fund = self.client.get(FUND).data
        self.assertEqual(fund["balance"], "300.00")
        self.assertEqual(fund["contributions_count"], 2)
        self.assertEqual(fund["last_contribution_date"], "2026-11-10")

        history = self.client.get(CONTRIBUTIONS).data
        self.assertEqual(history["count"], 2)
        self.assertEqual(
            [m["amount"] for m in history["results"]], ["200.00", "100.00"]
        )

        ranged = self.client.get(
            CONTRIBUTIONS, {"date_from": "2026-11-05"}
        ).data
        self.assertEqual(ranged["count"], 1)
        self.assertEqual(ranged["results"][0]["amount"], "200.00")

        self.client.delete(
            f"{MOVEMENTS}{second.data['movement']['id']}/"
        )
        after = self.client.get(FUND).data
        self.assertEqual(after["balance"], "100.00")
        self.assertEqual(after["contributions_count"], 1)

    # --- accounting isolation ------------------------------------------

    def test_fund_contribution_reduces_available_money_not_net_balance(self):
        self.income("1000.00")
        self.contribute("300.00", movement_date="2026-11-05")

        totals = self.client.get(MOVEMENTS, {"month": "2026-11"}).data["totals"]
        self.assertEqual(totals["income_total"], "1000.00")
        self.assertEqual(totals["expense_total"], "0.00")
        self.assertEqual(totals["savings_total"], "300.00")
        self.assertEqual(totals["net_balance"], "1000.00")
        self.assertEqual(totals["available_money"], "700.00")

        summary = self.client.get(
            DASHBOARD, {"period": "2026-11"}
        ).data["summary"]
        for key in (
            "income_total",
            "expense_total",
            "savings_total",
            "net_balance",
            "available_money",
        ):
            self.assertEqual(summary[key], totals[key], key)

    def test_fund_does_not_change_any_goal(self):
        goal = self.goal()
        self.contribute("300.00")
        self.contribute("50.00")

        detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(detail["saved_amount"], "0.00")
        self.assertEqual(detail["contributions_count"], 0)
        self.assertEqual(detail["remaining_amount"], "1000000.00")
        history = self.client.get(
            f"{GOALS}{goal['id']}/contributions/"
        ).data
        self.assertEqual(history["count"], 0)

        summary = self.client.get(GOALS).data["summary"]
        self.assertEqual(summary["total_saved"], "0.00")
        self.assertEqual(summary["goals_total"], 1)

        # The reverse also holds: goal contributions never feed the fund.
        goal_contribution = self.client.post(
            f"{GOALS}{goal['id']}/contributions/",
            {"amount": "100.00"},
            format="json",
            **idem()[0],
        )
        self.assertEqual(goal_contribution.status_code, 201, goal_contribution.data)
        self.assertEqual(self.client.get(FUND).data["balance"], "350.00")

    def test_fund_contribution_never_consumes_a_budget(self):
        budget = self.client.post(
            BUDGETS,
            {
                "category_id": str(category(self.user, "Alimentación").id),
                "period": "2026-11",
                "limit_amount": "300000.00",
            },
            format="json",
        )
        self.assertEqual(budget.status_code, 201, budget.data)
        self.expense("100000.00")
        before = self.client.get(f"{BUDGETS}{budget.data['id']}/").data

        self.contribute("999999.00", movement_date="2026-11-10")

        after = self.client.get(f"{BUDGETS}{budget.data['id']}/").data
        self.assertEqual(after["spent_amount"], before["spent_amount"])
        self.assertEqual(after["remaining_amount"], before["remaining_amount"])
        self.assertEqual(after["usage_percent"], before["usage_percent"])
        self.assertEqual(after["status"], before["status"])

        dashboard_budget = self.client.get(DASHBOARD).data["budget_summary"]
        self.assertEqual(dashboard_budget["spent_total"], "100000.00")
        self.assertEqual(dashboard_budget["usage_percent"], 33.33)

    # --- idempotency and validation ------------------------------------

    def test_repeated_idempotency_key_returns_the_same_contribution(self):
        headers, key = idem()
        payload = {"amount": "123.45", "movement_date": "2026-11-11"}
        first = self.client.post(CONTRIBUTIONS, payload, format="json", **headers)
        second = self.client.post(CONTRIBUTIONS, payload, format="json", **headers)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertNotIn("Idempotent-Replay", first)
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(
            first.data["movement"]["id"], second.data["movement"]["id"]
        )
        self.assertEqual(
            Movement.objects.filter(savings_fund__user=self.user).count(), 1
        )
        self.assertEqual(self.client.get(FUND).data["balance"], "123.45")

    def test_same_key_with_another_payload_is_409(self):
        headers, _ = idem()
        first = self.client.post(
            CONTRIBUTIONS, {"amount": "10.00"}, format="json", **headers
        )
        self.assertEqual(first.status_code, 201)
        conflict = self.client.post(
            CONTRIBUTIONS, {"amount": "20.00"}, format="json", **headers
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(
            conflict.data["error"]["code"], "idempotency_conflict"
        )
        self.assertEqual(
            Movement.objects.filter(savings_fund__user=self.user).count(), 1
        )

    def test_contribution_requires_a_valid_idempotency_key(self):
        missing = self.client.post(
            CONTRIBUTIONS, {"amount": "10.00"}, format="json"
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(
            missing.data["error"]["code"], "idempotency_key_required"
        )
        invalid = self.client.post(
            CONTRIBUTIONS,
            {"amount": "10.00"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="no-es-uuid",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(
            invalid.data["error"]["code"], "invalid_idempotency_key"
        )

    def test_amount_and_description_validation(self):
        for bad in ["0", "0.00", "-1", "1.234", "abc", "NaN", "Infinity", ""]:
            response = self.contribute(bad)
            self.assertEqual(response.status_code, 400, bad)
        too_long = self.contribute("10.00", description="x" * 256)
        self.assertEqual(too_long.status_code, 400)
        short = self.contribute("10.00", description="x")
        self.assertEqual(short.status_code, 400)
        empty = self.contribute("10.00")
        self.assertEqual(empty.status_code, 201)

    # --- movement editing and database shape ---------------------------

    def test_fund_transfer_can_change_amount_but_not_its_target(self):
        response = self.contribute("400.00")
        movement_id = response.data["movement"]["id"]
        fund_id = response.data["fund"]["id"]
        url = f"{MOVEMENTS}{movement_id}/"

        edited = self.client.patch(
            url, {"amount": "500.00"}, format="json"
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(self.client.get(FUND).data["balance"], "500.00")

        self.assertEqual(
            self.client.patch(
                url, {"savings_goal_id": str(self.goal()["id"])}, format="json"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch(
                url, {"savings_fund_id": fund_id}, format="json"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.patch(
                url,
                {"category_id": str(category(self.user, "Alimentación").id)},
                format="json",
            ).status_code,
            400,
        )

        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")

    def test_database_rejects_invalid_fund_transfer_shapes(self):
        fund = SavingsFund.objects.create(user=self.user)
        goal = SavingsGoal.objects.create(
            user=self.user,
            name="Meta válida",
            target_amount=Decimal("100.00"),
            deadline=date(2027, 1, 1),
        )
        food = category(self.user, "Alimentación")

        invalid_payloads = [
            # Both savings targets.
            {"savings_goal": goal, "savings_fund": fund},
            # No savings target.
            {"savings_goal": None, "savings_fund": None},
            # A transfer cannot have a category.
            {"category": food, "savings_fund": fund},
        ]
        for fields in invalid_payloads:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Movement.objects.create(
                    user=self.user,
                    movement_type="savings_transfer",
                    amount="10.00",
                    description="Forma inválida",
                    movement_date=TODAY,
                    **fields,
                )

        with self.assertRaises(IntegrityError), transaction.atomic():
            Movement.objects.create(
                user=self.user,
                movement_type="income",
                amount="10.00",
                description="Ingreso con fondo",
                movement_date=TODAY,
                category=food,
                savings_fund=fund,
            )

    # --- authentication and isolation -----------------------------------

    def test_endpoints_require_authentication(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.get(FUND).status_code, 401)
        self.assertEqual(anonymous.post(FUND, {}, format="json").status_code, 401)
        self.assertEqual(anonymous.get(CONTRIBUTIONS).status_code, 401)
        self.assertEqual(
            anonymous.post(
                CONTRIBUTIONS, {"amount": "10.00"}, format="json"
            ).status_code,
            401,
        )

    def test_each_user_only_sees_their_own_fund_and_history(self):
        other_client = auth_client(self.other)
        self.initialize(client=other_client)
        self.contribute(
            "900.00", client=other_client, movement_date="2026-11-10"
        )

        self.assertEqual(self.client.get(FUND).data["initialized"], False)
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")
        history = self.client.get(CONTRIBUTIONS).data
        self.assertEqual(history["count"], 0)

        mine = self.initialize()
        self.assertEqual(mine.status_code, 201)
        self.assertEqual(mine.data["balance"], "0.00")
        self.contribute("10.00")
        self.assertEqual(self.client.get(FUND).data["balance"], "10.00")

        other_fund = other_client.get(FUND).data
        self.assertEqual(other_fund["balance"], "900.00")
        self.assertEqual(other_client.get(CONTRIBUTIONS).data["count"], 1)

    # --- dashboard and reports coherence --------------------------------

    def test_dashboard_and_reports_include_fund_savings_consistently(self):
        self.income("2450000.00", day="2026-11-01")
        self.expense("735000.00", day="2026-11-03", name="Vivienda")
        self.expense(
            "294000.00", day="2026-11-08", name="Entretenimiento"
        )
        goal = self.goal(name="Estudios", target="9000000.00")
        goal_contribution = self.client.post(
            f"{GOALS}{goal['id']}/contributions/",
            {"amount": "100000.00", "movement_date": "2026-11-09"},
            format="json",
            **idem()[0],
        )
        self.assertEqual(goal_contribution.status_code, 201)
        self.contribute("300000.00", movement_date="2026-11-11")

        dashboard = self.client.get(DASHBOARD, {"period": "2026-11"}).data
        report = self.client.get(REPORTS).data
        for key in (
            "income_total",
            "expense_total",
            "savings_total",
            "net_balance",
            "available_money",
        ):
            self.assertEqual(
                dashboard["summary"][key], report["summary"][key], key
            )
        summary = dashboard["summary"]
        self.assertEqual(summary["income_total"], "2450000.00")
        self.assertEqual(summary["expense_total"], "1029000.00")
        self.assertEqual(summary["savings_total"], "400000.00")
        self.assertEqual(summary["net_balance"], "1421000.00")
        self.assertEqual(summary["available_money"], "1021000.00")
        self.assertEqual(summary["savings_accumulated"], "400000.00")

        self.assertEqual(
            Decimal(summary["available_money"]),
            Decimal(summary["net_balance"])
            - Decimal(summary["savings_total"]),
        )
        savings_section = report["rule_503020"]["sections"][2]
        self.assertEqual(
            savings_section["actual_amount"], summary["savings_total"]
        )
        names = [
            row["category"]["name"]
            for row in report["expenses_by_category"]
        ]
        self.assertNotIn("Fondo principal de ahorro", names)
        self.assertNotIn("Estudios", names)

        goal_detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(goal_detail["saved_amount"], "100000.00")
        self.assertEqual(self.client.get(FUND).data["balance"], "300000.00")
