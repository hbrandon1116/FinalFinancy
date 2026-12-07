from datetime import date
from decimal import Decimal
from queue import Queue
from threading import Barrier, Thread
from unittest import mock

from django.db import IntegrityError, connections, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from apps.common.exceptions import InsufficientFunds
from apps.common.tests.helpers import auth_client, category, idem, make_user
from apps.movements.models import Movement
from apps.savings import selectors, services
from apps.savings.models import SavingsFund, SavingsGoal

FUND = "/api/v1/savings-fund/"
CONTRIBUTIONS = "/api/v1/savings-fund/contributions/"
FUND_MOVEMENTS = "/api/v1/savings-fund/movements/"
WITHDRAWALS = "/api/v1/savings-fund/withdrawals/"
MOVEMENTS = "/api/v1/movements/"
GOALS = "/api/v1/savings-goals/"
DASHBOARD = "/api/v1/dashboard/summary/"
REPORTS = "/api/v1/reports/overview/"
BUDGETS = "/api/v1/budgets/"
TODAY = date(2026, 11, 15)


class FundWithdrawalAPITests(APITestCase):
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
        self,
        amount="100000.00",
        movement_date=None,
        key=None,
        client=None,
        **extra,
    ):
        headers, _ = idem(key)
        payload = {"amount": amount, **extra}
        if movement_date is not None:
            payload["movement_date"] = movement_date
        return (client or self.client).post(
            CONTRIBUTIONS, payload, format="json", **headers
        )

    def withdraw(
        self,
        amount="150000.00",
        description="Emergencia",
        movement_date=None,
        key=None,
        client=None,
        **extra,
    ):
        headers, _ = idem(key)
        payload = {"amount": amount, "description": description, **extra}
        if movement_date is not None:
            payload["movement_date"] = movement_date
        return (client or self.client).post(
            WITHDRAWALS, payload, format="json", **headers
        )

    def income(self, amount="1000000.00", day="2026-11-01"):
        response = self.client.post(
            MOVEMENTS,
            {
                "movement_type": "income",
                "amount": amount,
                "description": "Ingreso",
                "movement_date": day,
                "category_id": str(
                    category(self.user, "Salario", "income").id
                ),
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

    def budget(self, limit="300000.00", period="2026-11"):
        response = self.client.post(
            BUDGETS,
            {
                "category_id": str(category(self.user, "Alimentación").id),
                "period": period,
                "limit_amount": limit,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def totals(self, period="2026-11"):
        response = self.client.get(MOVEMENTS, {"month": period})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["totals"]

    # --- A. deleting a contribution -----------------------------------

    def test_delete_contribution_reduces_fund_balance_and_restores_available(self):
        self.income("1000.00")
        contributed = self.contribute("300.00", movement_date="2026-11-05")
        self.assertEqual(contributed.status_code, 201, contributed.data)
        movement_id = contributed.data["movement"]["id"]

        before = self.client.get(FUND).data
        self.assertEqual(before["balance"], "300.00")
        self.assertEqual(self.totals()["available_money"], "700.00")

        deleted = self.client.delete(
            f"{CONTRIBUTIONS}{movement_id}/"
        )
        self.assertEqual(deleted.status_code, 204, deleted.data)

        after = self.client.get(FUND).data
        self.assertEqual(after["balance"], "0.00")
        self.assertEqual(after["total_contributed"], "0.00")
        self.assertEqual(after["contributions_count"], 0)
        self.assertEqual(self.totals()["available_money"], "1000.00")
        self.assertEqual(self.totals()["savings_total"], "0.00")

    def test_delete_contribution_does_not_create_a_withdrawal_or_expense(self):
        self.income("1000.00")
        contributed = self.contribute("300.00", movement_date="2026-11-05")
        movement_id = contributed.data["movement"]["id"]

        self.assertEqual(
            self.client.delete(f"{CONTRIBUTIONS}{movement_id}/").status_code,
            204,
        )

        self.assertFalse(
            Movement.objects.filter(
                user=self.user,
                movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
            ).exists()
        )
        totals = self.totals()
        self.assertEqual(totals["expense_total"], "0.00")
        self.assertEqual(totals["savings_withdrawals"], "0.00")
        self.assertEqual(totals["savings_contributions"], "0.00")

    def test_delete_contribution_keeps_an_auditable_annulled_row(self):
        contributed = self.contribute("300.00")
        movement_id = contributed.data["movement"]["id"]

        self.assertEqual(
            self.client.delete(f"{CONTRIBUTIONS}{movement_id}/").status_code,
            204,
        )
        self.assertFalse(Movement.objects.filter(pk=movement_id).exists())
        audit = Movement.all_objects.get(pk=movement_id)
        self.assertIsNotNone(audit.voided_at)

    def test_cannot_delete_the_same_contribution_twice(self):
        contributed = self.contribute("300.00")
        movement_id = contributed.data["movement"]["id"]
        url = f"{CONTRIBUTIONS}{movement_id}/"

        self.assertEqual(self.client.delete(url).status_code, 204)
        second = self.client.delete(url)
        self.assertEqual(second.status_code, 404)
        self.assertEqual(second.data["error"]["code"], "not_found")
        self.assertEqual(
            Movement.all_objects.filter(pk=movement_id).count(), 1
        )
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")

    def test_cannot_delete_another_users_contribution(self):
        other_client = auth_client(self.other)
        other_contribution = self.contribute(
            "900.00", client=other_client, movement_date="2026-11-10"
        )
        self.assertEqual(other_contribution.status_code, 201)
        movement_id = other_contribution.data["movement"]["id"]

        response = self.client.delete(f"{CONTRIBUTIONS}{movement_id}/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["error"]["code"], "not_found")

        other_fund = other_client.get(FUND).data
        self.assertEqual(other_fund["balance"], "900.00")
        self.assertFalse(
            Movement.objects.filter(
                user=self.user, movement_type=Movement.TYPE_SAVINGS_TRANSFER
            ).exists()
        )

    def test_delete_contribution_does_not_affect_goals(self):
        goal = self.goal()
        goal_contribution = self.client.post(
            f"{GOALS}{goal['id']}/contributions/",
            {"amount": "200.00", "movement_date": "2026-11-04"},
            format="json",
            **idem()[0],
        )
        self.assertEqual(goal_contribution.status_code, 201)
        fund_contribution = self.contribute("300.00")

        self.client.delete(
            f"{CONTRIBUTIONS}{fund_contribution.data['movement']['id']}/"
        )

        detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(detail["saved_amount"], "200.00")
        self.assertEqual(detail["contributions_count"], 1)
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")

    def test_delete_contribution_does_not_modify_budgets(self):
        budget = self.budget()
        self.expense("100.00")
        before = self.client.get(f"{BUDGETS}{budget['id']}/").data

        contributed = self.contribute("300.00")
        self.assertEqual(
            self.client.delete(
                f"{CONTRIBUTIONS}{contributed.data['movement']['id']}/"
            ).status_code,
            204,
        )

        after = self.client.get(f"{BUDGETS}{budget['id']}/").data
        self.assertEqual(after["spent_amount"], before["spent_amount"])
        self.assertEqual(after["remaining_amount"], before["remaining_amount"])
        self.assertEqual(after["usage_percent"], before["usage_percent"])
        self.assertEqual(after["status"], before["status"])

    def test_delete_contribution_is_blocked_if_it_would_leave_negative_balance(self):
        contributed = self.contribute("100.00")
        movement_id = contributed.data["movement"]["id"]
        withdrawn = self.withdraw("80.00", description="Emergencia")
        self.assertEqual(withdrawn.status_code, 201, withdrawn.data)

        response = self.client.delete(f"{CONTRIBUTIONS}{movement_id}/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.data["error"]["code"], "fund_correction_blocked"
        )
        self.assertEqual(self.client.get(FUND).data["balance"], "20.00")
        self.assertIsNone(Movement.objects.get(pk=movement_id).voided_at)

    # --- B. withdrawals ------------------------------------------------

    def test_withdrawal_reduces_fund_balance(self):
        self.income("1000.00")
        self.contribute("500.00", movement_date="2026-11-05")

        response = self.withdraw(
            "150.00", description="Emergencia", movement_date="2026-11-12"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["movement"]["movement_type"], "savings_withdrawal")
        self.assertEqual(response.data["fund"]["balance"], "350.00")
        self.assertEqual(response.data["fund"]["total_contributed"], "500.00")
        self.assertEqual(response.data["fund"]["total_withdrawn"], "150.00")
        self.assertEqual(response.data["fund"]["withdrawals_count"], 1)
        self.assertEqual(self.client.get(FUND).data["balance"], "350.00")

    def test_withdrawal_increases_available_money_but_not_net_balance(self):
        self.income("1000.00")
        self.contribute("500.00", movement_date="2026-11-05")
        self.withdraw("150.00", movement_date="2026-11-12")

        totals = self.totals()
        self.assertEqual(totals["income_total"], "1000.00")
        self.assertEqual(totals["expense_total"], "0.00")
        self.assertEqual(totals["savings_contributions"], "500.00")
        self.assertEqual(totals["savings_withdrawals"], "150.00")
        self.assertEqual(totals["savings_total"], "350.00")
        self.assertEqual(totals["net_balance"], "1000.00")
        self.assertEqual(totals["available_money"], "650.00")

    def test_withdrawal_is_not_an_expense_or_income(self):
        self.income("1000.00")
        self.contribute("500.00")
        self.withdraw("150.00", movement_date="2026-11-12")

        totals = self.totals()
        self.assertEqual(totals["expense_total"], "0.00")
        self.assertEqual(totals["net_balance"], "1000.00")
        report = self.client.get(REPORTS).data
        names = [
            row["category"]["name"] for row in report["expenses_by_category"]
        ]
        self.assertNotIn("Fondo principal de ahorro", names)

    def test_withdrawal_preserves_reason_and_date_in_history(self):
        self.contribute("500.00", movement_date="2026-11-04")
        response = self.withdraw(
            "150.00",
            description="Reparación de vehículo",
            movement_date="2026-11-12",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data["movement"]["description"],
            "Reparación de vehículo",
        )
        self.assertEqual(
            response.data["movement"]["movement_date"], "2026-11-12"
        )

        history = self.client.get(FUND_MOVEMENTS).data
        self.assertEqual(history["count"], 2)
        withdrawal = next(
            row
            for row in history["results"]
            if row["movement_type"] == "savings_withdrawal"
        )
        self.assertEqual(withdrawal["description"], "Reparación de vehículo")
        self.assertEqual(withdrawal["movement_date"], "2026-11-12")
        self.assertEqual(withdrawal["amount"], "150.00")
        self.assertIsNone(withdrawal["category"])
        self.assertEqual(
            withdrawal["savings_fund"]["id"], response.data["fund"]["id"]
        )

        only_withdrawals = self.client.get(
            FUND_MOVEMENTS, {"movement_type": "savings_withdrawal"}
        ).data
        self.assertEqual(only_withdrawals["count"], 1)
        contributions = self.client.get(CONTRIBUTIONS).data
        self.assertEqual(contributions["count"], 1)
        self.assertEqual(
            contributions["results"][0]["movement_type"], "savings_transfer"
        )
        self.assertEqual(
            self.client.get(FUND).data["last_withdrawal_date"], "2026-11-12"
        )

    def test_withdrawal_rejects_invalid_amounts_and_missing_reason(self):
        self.contribute("500.00")
        for amount in ("0", "0.00", "-1", "1.234", "abc", ""):
            response = self.withdraw(amount, description="Emergencia")
            self.assertEqual(response.status_code, 400, amount)
        for description in (None, "", "x", "   "):
            payload = {"amount": "10.00", "description": description}
            response = self.client.post(
                WITHDRAWALS, payload, format="json", **idem()[0]
            )
            self.assertEqual(response.status_code, 400, description)
        self.assertEqual(self.client.get(FUND).data["balance"], "500.00")

    def test_withdrawal_rejects_amount_over_the_balance(self):
        self.contribute("100.00")
        response = self.withdraw("100.01", description="Emergencia")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "insufficient_funds")
        self.assertEqual(self.client.get(FUND).data["balance"], "100.00")
        self.assertFalse(
            Movement.objects.filter(
                user=self.user,
                movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
            ).exists()
        )

    def test_withdrawal_can_empty_the_fund_but_never_go_negative(self):
        self.contribute("100.00")
        first = self.withdraw("100.00", description="Emergencia")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")

        second = self.withdraw("0.01", description="Otra emergencia")
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.data["error"]["code"], "insufficient_funds")
        self.assertEqual(self.client.get(FUND).data["balance"], "0.00")

    def test_withdrawal_is_scoped_to_the_authenticated_user(self):
        self.contribute("500.00")
        other_client = auth_client(self.other)

        other_fund = other_client.get(FUND).data
        self.assertFalse(other_fund["initialized"])

        response = self.withdraw(
            "10.00", description="Intento ajeno", client=other_client
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["error"]["code"], "insufficient_funds")

        self.assertEqual(self.client.get(FUND).data["balance"], "500.00")
        self.assertEqual(other_client.get(FUND).data["balance"], "0.00")

        for forbidden in (
            {"fund_id": str(self.client.get(FUND).data["id"])},
            {"category_id": "00000000-0000-0000-0000-000000000001"},
            {"savings_goal_id": "00000000-0000-0000-0000-000000000002"},
        ):
            manipulated = self.withdraw(
                "10.00",
                description="Intento con relaciones ajenas",
                client=other_client,
                **forbidden,
            )
            self.assertEqual(manipulated.status_code, 400, forbidden)
            self.assertEqual(
                manipulated.data["error"]["code"], "validation_error"
            )
            self.assertEqual(self.client.get(FUND).data["balance"], "500.00")

    def test_withdrawal_idempotency_prevents_duplicates(self):
        self.contribute("500.00")
        headers, _ = idem()
        payload = {
            "amount": "100.00",
            "description": "Emergencia",
            "movement_date": "2026-11-12",
        }
        first = self.client.post(
            WITHDRAWALS, payload, format="json", **headers
        )
        second = self.client.post(
            WITHDRAWALS, payload, format="json", **headers
        )
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(
            first.data["movement"]["id"], second.data["movement"]["id"]
        )
        self.assertEqual(
            Movement.objects.filter(
                user=self.user,
                movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
            ).count(),
            1,
        )
        self.assertEqual(self.client.get(FUND).data["balance"], "400.00")

        conflict = self.client.post(
            WITHDRAWALS,
            {**payload, "amount": "101.00"},
            format="json",
            **headers,
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(
            conflict.data["error"]["code"], "idempotency_conflict"
        )
        self.assertEqual(self.client.get(FUND).data["balance"], "400.00")

    def test_withdrawal_requires_a_valid_idempotency_key(self):
        self.contribute("500.00")
        missing = self.client.post(
            WITHDRAWALS,
            {"amount": "10.00", "description": "Emergencia"},
            format="json",
        )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(
            missing.data["error"]["code"], "idempotency_key_required"
        )
        invalid = self.client.post(
            WITHDRAWALS,
            {"amount": "10.00", "description": "Emergencia"},
            format="json",
            HTTP_IDEMPOTENCY_KEY="no-es-uuid",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(
            invalid.data["error"]["code"], "invalid_idempotency_key"
        )

    def test_withdrawal_cannot_be_deleted_or_edited(self):
        self.contribute("500.00")
        withdrawal = self.withdraw("100.00", description="Emergencia")
        self.assertEqual(withdrawal.status_code, 201)
        movement_id = withdrawal.data["movement"]["id"]

        delete = self.client.delete(f"{MOVEMENTS}{movement_id}/")
        self.assertEqual(delete.status_code, 409)
        self.assertEqual(
            delete.data["error"]["code"], "withdrawal_immutable"
        )

        edit = self.client.patch(
            f"{MOVEMENTS}{movement_id}/",
            {"amount": "1.00"},
            format="json",
        )
        self.assertEqual(edit.status_code, 409)
        self.assertEqual(edit.data["error"]["code"], "withdrawal_immutable")

        wrong_endpoint = self.client.delete(
            f"{CONTRIBUTIONS}{movement_id}/"
        )
        self.assertEqual(wrong_endpoint.status_code, 404)
        self.assertEqual(self.client.get(FUND).data["balance"], "400.00")

    def test_withdrawal_does_not_affect_goals_or_budgets(self):
        goal = self.goal()
        goal_contribution = self.client.post(
            f"{GOALS}{goal['id']}/contributions/",
            {"amount": "200.00", "movement_date": "2026-11-04"},
            format="json",
            **idem()[0],
        )
        self.assertEqual(goal_contribution.status_code, 201)
        budget = self.budget()
        self.expense("100.00")
        before_budget = self.client.get(f"{BUDGETS}{budget['id']}/").data

        self.contribute("500.00", movement_date="2026-11-05")
        self.withdraw("100.00", movement_date="2026-11-12")

        goal_detail = self.client.get(f"{GOALS}{goal['id']}/").data
        self.assertEqual(goal_detail["saved_amount"], "200.00")
        self.assertEqual(goal_detail["contributions_count"], 1)
        after_budget = self.client.get(f"{BUDGETS}{budget['id']}/").data
        self.assertEqual(
            after_budget["spent_amount"], before_budget["spent_amount"]
        )
        self.assertEqual(
            after_budget["remaining_amount"], before_budget["remaining_amount"]
        )

    # --- reporting coherence -------------------------------------------

    def test_dashboard_and_reports_are_coherent_with_withdrawals(self):
        self.income("2450000.00", day="2026-11-01")
        self.expense("735000.00", day="2026-11-03", name="Vivienda")
        self.expense(
            "294000.00", day="2026-11-08", name="Entretenimiento"
        )
        self.contribute("400000.00", movement_date="2026-11-10")
        self.withdraw("150000.00", movement_date="2026-11-12")

        dashboard = self.client.get(DASHBOARD, {"period": "2026-11"}).data
        report = self.client.get(REPORTS).data
        for key in (
            "income_total",
            "expense_total",
            "savings_contributions",
            "savings_withdrawals",
            "savings_total",
            "net_balance",
            "available_money",
        ):
            self.assertEqual(
                dashboard["summary"][key], report["summary"][key], key
            )

        summary = dashboard["summary"]
        self.assertEqual(summary["savings_contributions"], "400000.00")
        self.assertEqual(summary["savings_withdrawals"], "150000.00")
        self.assertEqual(summary["savings_total"], "250000.00")
        self.assertEqual(summary["net_balance"], "1421000.00")
        self.assertEqual(summary["available_money"], "1171000.00")
        self.assertEqual(summary["savings_accumulated"], "250000.00")
        self.assertEqual(
            Decimal(summary["available_money"]),
            Decimal(summary["net_balance"])
            - Decimal(summary["savings_total"]),
        )
        savings_section = report["rule_503020"]["sections"][2]
        self.assertEqual(
            savings_section["actual_amount"], summary["savings_total"]
        )
        self.assertEqual(report["monthly"][0]["savings_total"], "250000.00")
        self.assertEqual(
            report["monthly"][0]["savings_contributions"], "400000.00"
        )
        self.assertEqual(
            report["monthly"][0]["savings_withdrawals"], "150000.00"
        )

    # --- database and authentication ------------------------------------

    def test_database_rejects_invalid_withdrawal_shapes(self):
        fund = SavingsFund.objects.create(user=self.user)
        goal = SavingsGoal.objects.create(
            user=self.user,
            name="Meta válida",
            target_amount=Decimal("100.00"),
            deadline=date(2027, 1, 1),
        )
        food = category(self.user, "Alimentación")

        invalid_payloads = [
            {"savings_goal": goal, "savings_fund": fund},
            {"savings_goal": goal, "savings_fund": None},
            {"savings_goal": None, "savings_fund": None},
            {"category": food, "savings_fund": fund},
        ]
        for fields in invalid_payloads:
            with self.assertRaises(IntegrityError), transaction.atomic():
                Movement.objects.create(
                    user=self.user,
                    movement_type="savings_withdrawal",
                    amount="10.00",
                    description="Forma inválida",
                    movement_date=TODAY,
                    **fields,
                )

    def test_new_endpoints_require_authentication(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.get(FUND_MOVEMENTS).status_code, 401)
        self.assertEqual(
            anonymous.post(
                WITHDRAWALS,
                {"amount": "10.00", "description": "Emergencia"},
                format="json",
            ).status_code,
            401,
        )
        self.assertEqual(
            anonymous.delete(
                f"{CONTRIBUTIONS}00000000-0000-0000-0000-000000000000/"
            ).status_code,
            401,
        )

    # --- regression -----------------------------------------------------

    def test_existing_contributions_still_work(self):
        response = self.contribute(
            "250.00", description="Ahorro mensual", movement_date="2026-11-02"
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            response.data["movement"]["movement_type"], "savings_transfer"
        )
        fund = self.client.get(FUND).data
        self.assertEqual(fund["balance"], "250.00")
        self.assertEqual(fund["total_contributed"], "250.00")
        self.assertEqual(fund["total_withdrawn"], "0.00")
        self.assertEqual(fund["contributions_count"], 1)
        self.assertEqual(fund["withdrawals_count"], 0)

    def test_budgets_still_exclude_all_savings_movements(self):
        budget = self.budget()
        self.expense("100.00")
        self.contribute("500.00")
        self.withdraw("100.00", description="Emergencia")

        detail = self.client.get(f"{BUDGETS}{budget['id']}/").data
        self.assertEqual(detail["spent_amount"], "100.00")
        dashboard = self.client.get(DASHBOARD).data["budget_summary"]
        self.assertEqual(dashboard["spent_total"], "100.00")


class ConcurrentWithdrawalTests(TransactionTestCase):
    """Real PostgreSQL row-lock test: two withdrawals cannot overdraw."""

    def setUp(self):
        self.user = make_user("concurrent@example.com")
        services.contribute_to_fund(
            self.user,
            amount=Decimal("500.00"),
            description="Aporte inicial",
        )

    def test_concurrent_withdrawals_do_not_overdraw(self):
        barrier = Barrier(2)
        results = Queue()

        def worker():
            try:
                barrier.wait(timeout=10)
                services.withdraw_from_fund(
                    self.user,
                    amount=Decimal("400.00"),
                    description="Retiro concurrente",
                )
                results.put("ok")
            except Exception as exc:  # noqa: BLE001 - asserted below
                results.put(exc)
            finally:
                connections.close_all()

        threads = [Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        outcomes = [results.get_nowait() for _ in range(results.qsize())]
        self.assertEqual(outcomes.count("ok"), 1, outcomes)
        errors = [item for item in outcomes if isinstance(item, Exception)]
        self.assertEqual(len(errors), 1, outcomes)
        self.assertIsInstance(errors[0], InsufficientFunds)

        fund = selectors.get_fund(self.user)
        self.assertEqual(selectors.fund_balance(fund), Decimal("100.00"))
        self.assertEqual(
            Movement.objects.filter(
                user=self.user,
                movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
            ).count(),
            1,
        )
