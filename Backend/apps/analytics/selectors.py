"""Dashboard and report aggregation selectors (read-only).

Totals come from ``apps.movements.selectors.aggregate_totals`` so Dashboard and
Reports share exactly the same formulas (business-rules.md §4, §9, §10).
"""

from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth

from apps.common.money import ZERO
from apps.movements.models import Movement
from apps.movements.selectors import in_range

_DEC = DecimalField(max_digits=16, decimal_places=2)


def _expenses(user, start, end):
    return in_range(
        Movement.objects.filter(user=user, movement_type=Movement.TYPE_EXPENSE),
        start,
        end,
    )


def expenses_by_category(user, start, end):
    """Expense totals per category, largest first. Savings never appear."""
    rows = (
        _expenses(user, start, end)
        .order_by()
        .values("category_id", "category__name")
        .annotate(total=Sum("amount"))
        .order_by("-total", "category__name")
    )
    return [
        {
            "id": str(row["category_id"]),
            "name": row["category__name"],
            "amount": row["total"],
        }
        for row in rows
    ]


def expenses_by_group(user, start, end) -> dict:
    """Expense totals per 50/30/20 group (``None`` = unclassified)."""
    rows = (
        _expenses(user, start, end)
        .order_by()
        .values("category__rule_503020_group")
        .annotate(total=Sum("amount"))
    )
    return {row["category__rule_503020_group"]: row["total"] for row in rows}


def monthly_totals(user, start, end) -> dict:
    """``{first_day_of_month: {income, expense, savings...}}`` for [start, end].

    ``savings`` is net (contributions minus withdrawals). The two gross values
    are also returned so reports can distinguish them.
    """
    rows = (
        in_range(Movement.objects.filter(user=user), start, end)
        .order_by()
        .annotate(month=TruncMonth("movement_date"))
        .values("month")
        .annotate(
            income=Coalesce(
                Sum("amount", filter=Q(movement_type=Movement.TYPE_INCOME)),
                Value(ZERO),
                output_field=_DEC,
            ),
            expense=Coalesce(
                Sum("amount", filter=Q(movement_type=Movement.TYPE_EXPENSE)),
                Value(ZERO),
                output_field=_DEC,
            ),
            savings_contributions=Coalesce(
                Sum(
                    "amount",
                    filter=Q(movement_type=Movement.TYPE_SAVINGS_TRANSFER),
                ),
                Value(ZERO),
                output_field=_DEC,
            ),
            savings_withdrawals=Coalesce(
                Sum(
                    "amount",
                    filter=Q(
                        movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL
                    ),
                ),
                Value(ZERO),
                output_field=_DEC,
            ),
        )
    )
    return {
        row["month"]: {
            "income": row["income"],
            "expense": row["expense"],
            "savings": (
                row["savings_contributions"] - row["savings_withdrawals"]
            ),
            "savings_contributions": row["savings_contributions"],
            "savings_withdrawals": row["savings_withdrawals"],
        }
        for row in rows
    }
