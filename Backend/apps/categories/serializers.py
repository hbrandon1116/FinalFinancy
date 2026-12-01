"""Category API serializers."""

from rest_framework import serializers

from apps.common.fields import UTCDateTimeField
from apps.common.validators import reject_unknown_fields

from .models import Category


class CategorySerializer(serializers.ModelSerializer):
    """CategoryResource (api-contract.md §3.2) and create/update input."""

    name = serializers.CharField(max_length=80, trim_whitespace=True)
    created_at = UTCDateTimeField(read_only=True)
    updated_at = UTCDateTimeField(read_only=True)

    class Meta:
        model = Category
        fields = [
            "id",
            "name",
            "kind",
            "rule_503020_group",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {
            "rule_503020_group": {"required": False, "allow_null": True},
        }

    def validate_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "El nombre debe tener entre 2 y 80 caracteres."
            )
        return value

    def validate(self, attrs):
        if self.instance is not None:
            reject_unknown_fields(
                self,
                ["kind"],
                "El tipo de la categoría no puede modificarse.",
            )
            kind = self.instance.kind
        else:
            kind = attrs.get("kind")

        group = attrs.get(
            "rule_503020_group",
            self.instance.rule_503020_group if self.instance else None,
        )
        if kind == Category.KIND_INCOME and group is not None:
            raise serializers.ValidationError(
                {
                    "rule_503020_group": [
                        "Las categorías de ingreso no participan en la "
                        "regla 50/30/20."
                    ]
                }
            )
        return attrs


class CategoryRefSerializer(serializers.ModelSerializer):
    """Compact category reference embedded in movements."""

    class Meta:
        model = Category
        fields = ["id", "name", "kind"]
