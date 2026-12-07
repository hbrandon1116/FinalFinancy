"""Savings API serializers (api-contract.md §3.5, §3.6, §9)."""

from rest_framework import serializers

from apps.common import dates
from apps.common.money import money
from apps.common.validators import amount_field, reject_unknown_fields

from . import selectors
from .models import FUND_NAME

READ_ONLY_FIELDS = [
    "status",
    "saved_amount",
    "remaining_amount",
    "progress_percent",
    "contributions_count",
    "archived_at",
]


class SavingsGoalSerializer(serializers.Serializer):
    """SavingsGoalResource. Expects a goal from ``selectors.goals_queryset``."""

    def to_representation(self, goal):
        today = dates.business_today()
        return {
            "id": str(goal.id),
            "name": goal.name,
            "description": goal.description,
            "target_amount": money(goal.target_amount),
            "saved_amount": money(goal.saved_amount),
            "remaining_amount": money(selectors.goal_remaining(goal)),
            "progress_percent": selectors.goal_progress_percent(goal),
            "status": selectors.goal_status(goal, today),
            "deadline": goal.deadline.isoformat(),
            "contributions_count": goal.contributions_count,
            "archived_at": (
                goal.archived_at.isoformat().replace("+00:00", "Z")
                if goal.archived_at
                else None
            ),
            "created_at": goal.created_at.isoformat().replace("+00:00", "Z"),
            "updated_at": goal.updated_at.isoformat().replace("+00:00", "Z"),
        }


def goal_brief(goal) -> dict:
    """Compact goal block embedded in a contribution response."""
    return {
        "id": str(goal.id),
        "name": goal.name,
        "saved_amount": money(goal.saved_amount),
        "remaining_amount": money(selectors.goal_remaining(goal)),
        "progress_percent": selectors.goal_progress_percent(goal),
        "status": selectors.goal_status(goal),
    }


def fund_payload(fund) -> dict:
    """SavingsFundResource, including the zeroed uninitialized representation."""
    if fund is None:
        return {
            "id": None,
            "name": FUND_NAME,
            "initialized": False,
            "balance": money(0),
            "total_contributed": money(0),
            "total_withdrawn": money(0),
            "contributions_count": 0,
            "withdrawals_count": 0,
            "last_contribution_date": None,
            "last_withdrawal_date": None,
            "last_movement_date": None,
            "created_at": None,
            "updated_at": None,
        }
    return {
        "id": str(fund.id),
        "name": FUND_NAME,
        "initialized": True,
        "balance": money(selectors.fund_balance(fund)),
        "total_contributed": money(fund.total_contributed),
        "total_withdrawn": money(fund.total_withdrawn),
        "contributions_count": fund.contributions_count,
        "withdrawals_count": fund.withdrawals_count,
        "last_contribution_date": (
            fund.last_contribution_date.isoformat()
            if fund.last_contribution_date
            else None
        ),
        "last_withdrawal_date": (
            fund.last_withdrawal_date.isoformat()
            if fund.last_withdrawal_date
            else None
        ),
        "last_movement_date": (
            fund.last_movement_date.isoformat()
            if fund.last_movement_date
            else None
        ),
        "created_at": fund.created_at.isoformat().replace("+00:00", "Z"),
        "updated_at": fund.updated_at.isoformat().replace("+00:00", "Z"),
    }


def fund_brief(fund) -> dict:
    """Compact fund block embedded in a fund movement response."""
    return {
        "id": str(fund.id),
        "name": FUND_NAME,
        "balance": money(selectors.fund_balance(fund)),
        "total_contributed": money(fund.total_contributed),
        "total_withdrawn": money(fund.total_withdrawn),
        "contributions_count": fund.contributions_count,
        "withdrawals_count": fund.withdrawals_count,
    }


class SavingsGoalInputSerializer(serializers.Serializer):
    """Create/update payload. Computed fields are rejected with 400."""

    name = serializers.CharField(max_length=100, trim_whitespace=True)
    description = serializers.CharField(
        max_length=2000, allow_null=True, allow_blank=True, required=False
    )
    target_amount = amount_field()
    deadline = serializers.DateField()

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "El nombre debe tener entre 2 y 100 caracteres."
            )
        return value

    def validate_description(self, value):
        if value is None:
            return None
        return value.strip() or None

    def validate_deadline(self, value):
        # Past deadlines are only accepted when editing (status recalculates).
        if self.instance is None and value < dates.business_today():
            raise serializers.ValidationError(
                "La fecha límite no puede ser anterior a hoy."
            )
        return value

    def validate(self, attrs):
        reject_unknown_fields(
            self,
            READ_ONLY_FIELDS,
            "Este campo es calculado o de solo lectura.",
        )
        return attrs


class ContributionInputSerializer(serializers.Serializer):
    amount = amount_field()
    movement_date = serializers.DateField(required=False)
    description = serializers.CharField(
        max_length=255, required=False, trim_whitespace=True
    )

    def validate_description(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "La descripción debe tener entre 2 y 255 caracteres."
            )
        return value


class WithdrawalInputSerializer(serializers.Serializer):
    """POST /savings-fund/withdrawals/ — amount and mandatory reason."""

    amount = amount_field()
    description = serializers.CharField(
        max_length=255, required=True, trim_whitespace=True
    )
    movement_date = serializers.DateField(required=False)

    def validate_description(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "El motivo debe tener entre 2 y 255 caracteres."
            )
        return value

    def validate(self, attrs):
        reject_unknown_fields(
            self,
            [
                "savings_fund_id",
                "fund_id",
                "category_id",
                "savings_goal_id",
                "user",
                "movement_type",
            ],
            "El retiro se aplica siempre al fondo del usuario autenticado.",
        )
        return attrs
