"""Shared validators for amounts, periods and text fields."""

from decimal import Decimal

from rest_framework import serializers

from . import dates

MAX_AMOUNT_DIGITS = 14
AMOUNT_DECIMALS = 2
MIN_AMOUNT = Decimal("0.01")


def amount_field(**kwargs):
    """DecimalField that accepts and returns positive 2-decimal strings."""
    options = {
        "max_digits": MAX_AMOUNT_DIGITS,
        "decimal_places": AMOUNT_DECIMALS,
        "min_value": MIN_AMOUNT,
        "coerce_to_string": True,
        "error_messages": {
            "min_value": "El monto debe ser mayor que cero.",
            "max_digits": "El monto admite como máximo 14 dígitos.",
            "max_decimal_places": "El monto admite como máximo 2 decimales.",
            "max_whole_digits": "El monto es demasiado grande.",
        },
    }
    options.update(kwargs)
    return serializers.DecimalField(**options)


class PeriodField(serializers.Field):
    """``YYYY-MM`` in the API, first day of the month internally."""

    default_error_messages = {
        "invalid": "El periodo debe tener el formato YYYY-MM.",
    }

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        try:
            return dates.parse_period(data)
        except ValueError:
            self.fail("invalid")

    def to_representation(self, value):
        return dates.format_period(value)


def reject_unknown_fields(serializer, forbidden, message=None):
    """Fail with 400 when the payload carries read-only/forbidden fields."""
    data = getattr(serializer, "initial_data", None) or {}
    present = [name for name in forbidden if name in data]
    if present:
        raise serializers.ValidationError(
            {
                name: [message or "Este campo no puede enviarse."]
                for name in present
            }
        )
