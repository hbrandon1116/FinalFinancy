"""Budget API serializers (api-contract.md §3.4, §8)."""

from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.categories.models import Category
from apps.common.fields import UTCDateTimeField
from apps.common.money import money, percent
from apps.common.validators import PeriodField, amount_field, reject_unknown_fields

from . import selectors


class BudgetSerializer(serializers.Serializer):
    """BudgetResource. Expects ``spent_amount`` already attached."""

    id = serializers.UUIDField(read_only=True)
    created_at = UTCDateTimeField(read_only=True)
    updated_at = UTCDateTimeField(read_only=True)

    def to_representation(self, budget):
        base = super().to_representation(budget)
        return {
            "id": base["id"],
            "period": PeriodField().to_representation(budget.period_start),
            "category": {
                "id": str(budget.category.id),
                "name": budget.category.name,
            },
            "limit_amount": money(budget.limit_amount),
            "spent_amount": money(budget.spent_amount),
            "remaining_amount": money(selectors.budget_remaining(budget)),
            "exceeded_amount": money(selectors.budget_exceeded(budget)),
            "usage_percent": percent(budget.spent_amount, budget.limit_amount),
            "status": selectors.budget_status(budget),
            "created_at": base["created_at"],
            "updated_at": base["updated_at"],
        }


class BudgetCreateSerializer(serializers.Serializer):
    category_id = serializers.UUIDField()
    period = PeriodField()
    limit_amount = amount_field()

    def validate(self, attrs):
        user = self.context["request"].user
        try:
            category = Category.objects.get(
                pk=attrs.pop("category_id"), user=user
            )
        except Category.DoesNotExist as exc:
            raise NotFound("La categoría no existe.") from exc
        if category.kind != Category.KIND_EXPENSE:
            raise serializers.ValidationError(
                {
                    "category_id": [
                        "Solo las categorías de gasto admiten presupuesto."
                    ]
                }
            )
        attrs["category"] = category
        attrs["period_start"] = attrs.pop("period")
        return attrs


class BudgetUpdateSerializer(serializers.Serializer):
    period = PeriodField(required=False)
    limit_amount = amount_field(required=False)

    def validate(self, attrs):
        reject_unknown_fields(
            self,
            ["category_id", "category", "user_id"],
            "La categoría de un presupuesto no puede cambiarse.",
        )
        if not attrs:
            raise serializers.ValidationError(
                "Debe enviar al menos un campo para actualizar."
            )
        if "period" in attrs:
            attrs["period_start"] = attrs.pop("period")
        return attrs
