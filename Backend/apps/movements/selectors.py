"""Read-side queries for movements and the shared accounting aggregates.

Every total in the product (movements list, dashboard, reports) is computed
here so the formulas of docs/backend/business-rules.md exist exactly once.
"""

from decimal import Decimal

from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework import serializers

from apps.common import dates
from apps.common.money import ZERO, money

from .models import Movement

_DEC = DecimalField(max_digits=16, decimal_places=2)

ORDERING_FIELDS = {
    "movement_date",
    "-movement_date",
    "created_at",
    "-created_at",
    "amount",
    "-amount",
}


def _sum_for(movement_type):
    return Coalesce(
        Sum("amount", filter=Q(movement_type=movement_type)),
        Value(ZERO),
        output_field=_DEC,
    )


def aggregate_totals(queryset) -> dict:
    """Raw Decimal totals of a movement queryset (business-rules.md §4)."""
    data = queryset.order_by().aggregate(
        income_total=_sum_for(Movement.TYPE_INCOME),
        expense_total=_sum_for(Movement.TYPE_EXPENSE),
        savings_contributions=_sum_for(Movement.TYPE_SAVINGS_TRANSFER),
        savings_withdrawals=_sum_for(Movement.TYPE_SAVINGS_WITHDRAWAL),
    )
    income = data["income_total"]
    expense = data["expense_total"]
    contributions = data["savings_contributions"]
    withdrawals = data["savings_withdrawals"]
    # Net savings for the period: contributions minus withdrawals. With no
    # withdrawals this is identical to the previous gross-contribution value.
    savings = contributions - withdrawals
    return {
        "income_total": income,
        "expense_total": expense,
        "savings_contributions": contributions,
        "savings_withdrawals": withdrawals,
        "savings_total": savings,
        "net_balance": income - expense,
        "available_money": income - expense - savings,
    }


def format_totals(totals: dict) -> dict:
    return {key: money(value) for key, value in totals.items()}


def user_movements(user):
    return Movement.objects.filter(user=user).select_related(
        "category", "savings_goal", "savings_fund"
    )


def in_range(queryset, start, end):
    """Inclusive business-date range."""
    return queryset.filter(movement_date__gte=start, movement_date__lte=end)


def savings_accumulated(user) -> Decimal:
    """All-time net savings (contributions minus withdrawals), archived goals."""
    data = Movement.objects.filter(
        user=user,
        movement_type__in=[
            Movement.TYPE_SAVINGS_TRANSFER,
            Movement.TYPE_SAVINGS_WITHDRAWAL,
        ],
    ).aggregate(
        contributions=Coalesce(
            Sum(
                "amount",
                filter=Q(movement_type=Movement.TYPE_SAVINGS_TRANSFER),
            ),
            Value(ZERO),
            output_field=_DEC,
        ),
        withdrawals=Coalesce(
            Sum(
                "amount",
                filter=Q(movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL),
            ),
            Value(ZERO),
            output_field=_DEC,
        ),
    )
    return data["contributions"] - data["withdrawals"]


class MovementFilterSerializer(serializers.Serializer):
    """Validates the query string of GET /movements/ (api-contract.md §7.1)."""

    movement_type = serializers.ChoiceField(
        choices=[value for value, _ in Movement.TYPE_CHOICES], required=False
    )
    category = serializers.UUIDField(required=False)
    savings_goal = serializers.UUIDField(required=False)
    savings_fund = serializers.UUIDField(required=False)
    month = serializers.CharField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    search = serializers.CharField(required=False, allow_blank=True)
    ordering = serializers.CharField(required=False, allow_blank=True)

    def validate_month(self, value):
        try:
            return dates.parse_period(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_ordering(self, value):
        tokens = [token.strip() for token in value.split(",") if token.strip()]
        invalid = [token for token in tokens if token not in ORDERING_FIELDS]
        if invalid:
            raise serializers.ValidationError(
                "Orden no permitido: " + ", ".join(invalid)
            )
        return tokens

    def validate(self, attrs):
        if "month" in attrs and ("date_from" in attrs or "date_to" in attrs):
            raise serializers.ValidationError(
                "month no puede combinarse con date_from/date_to."
            )
        start, end = attrs.get("date_from"), attrs.get("date_to")
        if start and end and end < start:
            raise serializers.ValidationError(
                {"date_to": ["date_to no puede ser anterior a date_from."]}
            )
        return attrs


def filter_movements(queryset, params: dict):
    """Apply validated filters from ``MovementFilterSerializer``."""
    if "movement_type" in params:
        queryset = queryset.filter(movement_type=params["movement_type"])
    if "category" in params:
        queryset = queryset.filter(category_id=params["category"])
    if "savings_goal" in params:
        queryset = queryset.filter(savings_goal_id=params["savings_goal"])
    if "savings_fund" in params:
        queryset = queryset.filter(savings_fund_id=params["savings_fund"])
    if "month" in params:
        start = params["month"]
        queryset = in_range(queryset, start, dates.month_end(start))
    if "date_from" in params:
        queryset = queryset.filter(movement_date__gte=params["date_from"])
    if "date_to" in params:
        queryset = queryset.filter(movement_date__lte=params["date_to"])
    search = (params.get("search") or "").strip()
    if search:
        queryset = queryset.filter(
            Q(description__icontains=search)
            | Q(category__name__icontains=search)
        )
    return queryset


def order_movements(queryset, tokens=None):
    tokens = tokens or ["-movement_date", "-created_at"]
    # ``id`` makes pagination deterministic when dates/amounts tie.
    return queryset.order_by(*tokens, "-created_at", "id")
