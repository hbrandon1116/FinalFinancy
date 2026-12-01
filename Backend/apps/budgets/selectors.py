"""Read-side queries for budgets (business-rules.md §6).

Spent amounts only ever sum ``expense`` movements of the budget's category and
calendar month, so savings transfers can never consume a budget.
"""

from decimal import Decimal

from django.db.models import Sum

from apps.common import dates
from apps.common.money import ZERO, money, percent, percent_exact
from apps.movements.models import Movement

from .models import Budget

STATUS_NORMAL = "normal"
STATUS_WARNING = "warning"
STATUS_EXCEEDED = "exceeded"


def budgets_queryset(user):
    return Budget.objects.filter(user=user).select_related("category")


def attach_spent(budgets):
    """Set ``spent_amount`` on every budget (one query per distinct month)."""
    budgets = list(budgets)
    by_period = {}
    for budget in budgets:
        by_period.setdefault(budget.period_start, []).append(budget)

    for period_start, group in by_period.items():
        end = dates.month_end(period_start)
        rows = (
            Movement.objects.filter(
                user=group[0].user_id,
                movement_type=Movement.TYPE_EXPENSE,
                category_id__in=[b.category_id for b in group],
                movement_date__gte=period_start,
                movement_date__lte=end,
            )
            .order_by()
            .values("category_id")
            .annotate(total=Sum("amount"))
        )
        spent = {row["category_id"]: row["total"] for row in rows}
        for budget in group:
            budget.spent_amount = spent.get(budget.category_id, ZERO)
    return budgets


def budget_status(budget) -> str:
    """Thresholds use the exact (unrounded) percentage: 80 and 100 inclusive."""
    usage = percent_exact(budget.spent_amount, budget.limit_amount)
    if usage > 100:
        return STATUS_EXCEEDED
    if usage >= 80:
        return STATUS_WARNING
    return STATUS_NORMAL


def budget_remaining(budget) -> Decimal:
    return max(Decimal("0"), budget.limit_amount - budget.spent_amount)


def budget_exceeded(budget) -> Decimal:
    return max(Decimal("0"), budget.spent_amount - budget.limit_amount)


def budget_summary(budgets, period_start) -> dict:
    """Aggregate block over the budgets of one period."""
    budgets = list(budgets)
    budgeted = sum((b.limit_amount for b in budgets), ZERO)
    spent = sum((b.spent_amount for b in budgets), ZERO)
    return {
        "period": dates.format_period(period_start),
        "budgeted_total": money(budgeted),
        "spent_total": money(spent),
        "remaining_total": money(sum((budget_remaining(b) for b in budgets), ZERO)),
        "exceeded_total": money(sum((budget_exceeded(b) for b in budgets), ZERO)),
        "usage_percent": percent(spent, budgeted),
        "budgets_count": len(budgets),
    }


def month_budget_summary(user, period_start) -> dict:
    """Budget summary for a user and month (dashboard)."""
    budgets = attach_spent(budgets_queryset(user).filter(period_start=period_start))
    return budget_summary(budgets, period_start)
