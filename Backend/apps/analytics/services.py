"""Dashboard and report calculations (business-rules.md §8–§10).

Read-only: nothing here writes to the database.
"""

from datetime import date
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.budgets.selectors import month_budget_summary
from apps.common import dates
from apps.common.money import ZERO, money, percent, q2
from apps.movements import selectors as movement_selectors
from apps.movements.serializers import MovementSerializer

from . import selectors

RULE_SECTIONS = [
    ("needs", "Necesidades", 50),
    ("wants", "Deseos", 30),
    ("savings", "Ahorro", 20),
]

PRESET_LABELS = {
    "current_month": "Mes actual",
    "previous_month": "Mes anterior",
    "last_3_months": "Últimos 3 meses",
    "last_6_months": "Últimos 6 meses",
    "current_year": "Año actual",
    "custom": "Personalizado",
}


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------


def resolve_preset(preset, *, today, date_from=None, date_to=None):
    """Return ``(from, to)`` for a report preset using full calendar months."""
    if preset not in PRESET_LABELS:
        raise ValidationError({"period": ["Periodo no reconocido."]})

    current = dates.month_start(today)
    if preset == "current_month":
        return current, dates.month_end(current)
    if preset == "previous_month":
        previous = dates.add_months(current, -1)
        return previous, dates.month_end(previous)
    if preset == "last_3_months":
        return dates.add_months(current, -2), dates.month_end(current)
    if preset == "last_6_months":
        return dates.add_months(current, -5), dates.month_end(current)
    if preset == "current_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)

    errors = {}
    if date_from is None:
        errors["from"] = ["Obligatorio cuando period=custom."]
    if date_to is None:
        errors["to"] = ["Obligatorio cuando period=custom."]
    if errors:
        raise ValidationError(errors)
    if date_to < date_from:
        raise ValidationError({"to": ["to no puede ser anterior a from."]})
    return date_from, date_to


# ---------------------------------------------------------------------------
# Rule 50/30/20
# ---------------------------------------------------------------------------


def rule_503020(*, base_income, needs, wants, savings, expense_total):
    """50/30/20 sections over total income (never over expenses)."""
    amounts = {"needs": needs, "wants": wants, "savings": savings}
    sections = []
    for key, label, target in RULE_SECTIONS:
        actual = amounts[key]
        if base_income > 0:
            actual_percent = q2(actual / base_income * 100)
            recommended = q2(base_income * target / 100)
            difference_percent = actual_percent - target
            difference_amount = actual - recommended
        else:
            # No income: percentages, recommendations and differences are 0;
            # the real amounts stay visible.
            actual_percent = Decimal("0")
            recommended = ZERO
            difference_percent = Decimal("0")
            difference_amount = ZERO
        sections.append(
            {
                "key": key,
                "label": label,
                "percentage": target,
                "actual_percent": float(actual_percent),
                "actual_amount": money(actual),
                "recommended_amount": money(recommended),
                "difference_percent": float(q2(difference_percent)),
                "difference_amount": money(difference_amount),
            }
        )
    return {
        "base_income": money(base_income),
        "sections": sections,
        "unclassified_expense": money(expense_total - needs - wants),
    }


def _rule_for(user, start, end, totals):
    groups = selectors.expenses_by_group(user, start, end)
    return rule_503020(
        base_income=totals["income_total"],
        needs=groups.get("needs", ZERO),
        wants=groups.get("wants", ZERO),
        savings=totals["savings_total"],
        expense_total=totals["expense_total"],
    )


def _totals_for(user, start, end):
    queryset = movement_selectors.in_range(
        movement_selectors.user_movements(user), start, end
    )
    return movement_selectors.aggregate_totals(queryset)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


def dashboard_summary(user, *, period_start, recent_limit):
    start = period_start
    end = dates.month_end(period_start)
    totals = _totals_for(user, start, end)

    budget = month_budget_summary(user, period_start)
    budget.pop("period", None)

    recent = movement_selectors.order_movements(
        movement_selectors.in_range(
            movement_selectors.user_movements(user), start, end
        )
    )[:recent_limit]

    summary = movement_selectors.format_totals(totals)
    summary["savings_accumulated"] = money(
        movement_selectors.savings_accumulated(user)
    )

    return {
        "period": {
            "value": dates.format_period(period_start),
            "from": start.isoformat(),
            "to": end.isoformat(),
        },
        "summary": summary,
        "budget_summary": budget,
        "rule_503020": _rule_for(user, start, end, totals),
        "recent_movements": MovementSerializer(recent, many=True).data,
    }


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def reports_overview(user, *, preset, start, end):
    totals = _totals_for(user, start, end)
    expense_total = totals["expense_total"]

    monthly = []
    evolution = []
    accumulated_net = ZERO
    accumulated_available = ZERO
    by_month = selectors.monthly_totals(user, start, end)

    for month in dates.iter_months(start, end):
        values = by_month.get(month, {})
        income = values.get("income", ZERO)
        expense = values.get("expense", ZERO)
        savings = values.get("savings", ZERO)
        savings_contributions = values.get("savings_contributions", ZERO)
        savings_withdrawals = values.get("savings_withdrawals", ZERO)
        net = income - expense
        available = income - expense - savings
        accumulated_net += net
        accumulated_available += available
        label = dates.format_period(month)
        monthly.append(
            {
                "period": label,
                "income_total": money(income),
                "expense_total": money(expense),
                "savings_total": money(savings),
                "savings_contributions": money(savings_contributions),
                "savings_withdrawals": money(savings_withdrawals),
                "net_balance": money(net),
                "available_money": money(available),
            }
        )
        evolution.append(
            {
                "period": label,
                "net_balance": money(net),
                "accumulated_net_balance": money(accumulated_net),
                "available_money": money(available),
                "accumulated_available_money": money(accumulated_available),
            }
        )

    categories = [
        {
            "category": {"id": row["id"], "name": row["name"]},
            "amount": money(row["amount"]),
            "percentage": percent(row["amount"], expense_total),
        }
        for row in selectors.expenses_by_category(user, start, end)
    ]

    return {
        "period": {
            "preset": preset,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "label": PRESET_LABELS[preset],
        },
        "summary": movement_selectors.format_totals(totals),
        "monthly": monthly,
        "expenses_by_category": categories,
        "balance_evolution": evolution,
        "rule_503020": _rule_for(user, start, end, totals),
    }
