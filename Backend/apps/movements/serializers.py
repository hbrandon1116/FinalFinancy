"""Movement API serializers (api-contract.md §3.3, §7)."""

from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.categories.models import Category
from apps.common.exceptions import ArchivedGoal, WithdrawalImmutable
from apps.common.fields import UTCDateTimeField
from apps.common.validators import amount_field, reject_unknown_fields
from apps.savings.models import FUND_NAME, SavingsGoal

from .models import Movement

CONTRIBUTION_HINT = (
    "Los aportes a ahorro se crean con "
    "POST /api/v1/savings-goals/{id}/contributions/ o "
    "POST /api/v1/savings-fund/contributions/. Los retiros se crean con "
    "POST /api/v1/savings-fund/withdrawals/."
)


class MovementSerializer(serializers.ModelSerializer):
    """MovementResource."""

    category = serializers.SerializerMethodField()
    savings_goal = serializers.SerializerMethodField()
    savings_fund = serializers.SerializerMethodField()
    amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, coerce_to_string=True
    )
    created_at = UTCDateTimeField(read_only=True)
    updated_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = Movement
        fields = [
            "id",
            "movement_type",
            "amount",
            "description",
            "movement_date",
            "category",
            "savings_goal",
            "savings_fund",
            "created_at",
            "updated_at",
        ]

    def get_category(self, obj):
        if obj.category is None:
            return None
        return {
            "id": str(obj.category.id),
            "name": obj.category.name,
            "kind": obj.category.kind,
        }

    def get_savings_goal(self, obj):
        if obj.savings_goal is None:
            return None
        return {"id": str(obj.savings_goal.id), "name": obj.savings_goal.name}

    def get_savings_fund(self, obj):
        if obj.savings_fund is None:
            return None
        return {"id": str(obj.savings_fund.id), "name": FUND_NAME}


def _owned_category(user, category_id):
    try:
        return Category.objects.get(pk=category_id, user=user)
    except Category.DoesNotExist as exc:
        raise NotFound("La categoría no existe.") from exc


def _owned_goal(user, goal_id):
    try:
        return SavingsGoal.objects.get(pk=goal_id, user=user)
    except SavingsGoal.DoesNotExist as exc:
        raise NotFound("La meta de ahorro no existe.") from exc


def _clean_description(value):
    value = value.strip()
    if len(value) < 2:
        raise serializers.ValidationError(
            "La descripción debe tener entre 2 y 255 caracteres."
        )
    return value


class MovementCreateSerializer(serializers.Serializer):
    """POST /movements/ — income or expense only."""

    movement_type = serializers.CharField()
    amount = amount_field()
    description = serializers.CharField(max_length=255, trim_whitespace=True)
    movement_date = serializers.DateField(required=False)
    category_id = serializers.UUIDField()

    def validate_movement_type(self, value):
        if value in (
            Movement.TYPE_SAVINGS_TRANSFER,
            Movement.TYPE_SAVINGS_WITHDRAWAL,
        ):
            raise serializers.ValidationError(CONTRIBUTION_HINT)
        if value not in (Movement.TYPE_INCOME, Movement.TYPE_EXPENSE):
            raise serializers.ValidationError(
                "El tipo debe ser income o expense."
            )
        return value

    def validate_description(self, value):
        return _clean_description(value)

    def validate(self, attrs):
        reject_unknown_fields(
            self,
            ["savings_goal_id", "savings_fund_id"],
            "Este endpoint no acepta relaciones de ahorro. "
            + CONTRIBUTION_HINT,
        )
        user = self.context["request"].user
        category = _owned_category(user, attrs.pop("category_id"))
        if category.kind != attrs["movement_type"]:
            raise serializers.ValidationError(
                {
                    "category_id": [
                        "El tipo de la categoría no coincide con el tipo "
                        "del movimiento."
                    ]
                }
            )
        attrs["category"] = category
        return attrs


class MovementUpdateSerializer(serializers.Serializer):
    """PATCH /movements/{id}/ — never changes the movement type."""

    amount = amount_field(required=False)
    description = serializers.CharField(
        max_length=255, trim_whitespace=True, required=False
    )
    movement_date = serializers.DateField(required=False)
    category_id = serializers.UUIDField(required=False, allow_null=True)
    savings_goal_id = serializers.UUIDField(required=False, allow_null=True)
    savings_fund_id = serializers.UUIDField(required=False, allow_null=True)

    def validate_description(self, value):
        return _clean_description(value)

    def validate(self, attrs):
        reject_unknown_fields(
            self, ["movement_type"], "El tipo del movimiento es inmutable."
        )
        if not attrs:
            raise serializers.ValidationError(
                "Debe enviar al menos un campo para actualizar."
            )

        movement = self.instance
        if movement.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
            raise WithdrawalImmutable()

        if "savings_fund_id" in attrs:
            raise serializers.ValidationError(
                {
                    "savings_fund_id": [
                        "La relación de un aporte con el fondo no se puede "
                        "modificar."
                    ]
                }
            )

        user = self.context["request"].user

        if movement.movement_type == Movement.TYPE_SAVINGS_TRANSFER:
            if attrs.get("category_id") is not None:
                raise serializers.ValidationError(
                    {"category_id": ["Una transferencia no tiene categoría."]}
                )
            attrs.pop("category_id", None)
            if movement.savings_fund_id is not None:
                if "savings_goal_id" in attrs:
                    raise serializers.ValidationError(
                        {
                            "savings_goal_id": [
                                "Un aporte al fondo no puede convertirse en "
                                "aporte a una meta."
                            ]
                        }
                    )
            elif "savings_goal_id" in attrs:
                goal_id = attrs.pop("savings_goal_id")
                if goal_id is None:
                    raise serializers.ValidationError(
                        {
                            "savings_goal_id": [
                                "Una transferencia requiere una meta."
                            ]
                        }
                    )
                goal = _owned_goal(user, goal_id)
                if goal.archived_at is not None and goal.pk != movement.savings_goal_id:
                    raise ArchivedGoal()
                attrs["savings_goal"] = goal
        else:
            if attrs.get("savings_goal_id") is not None:
                raise serializers.ValidationError(
                    {
                        "savings_goal_id": [
                            "Un ingreso o gasto no puede tener meta de ahorro."
                        ]
                    }
                )
            attrs.pop("savings_goal_id", None)
            if "category_id" in attrs:
                category_id = attrs.pop("category_id")
                if category_id is None:
                    raise serializers.ValidationError(
                        {"category_id": ["La categoría es obligatoria."]}
                    )
                category = _owned_category(user, category_id)
                if category.kind != movement.movement_type:
                    raise serializers.ValidationError(
                        {
                            "category_id": [
                                "El tipo de la categoría no coincide con el "
                                "tipo del movimiento."
                            ]
                        }
                    )
                attrs["category"] = category
        return attrs
