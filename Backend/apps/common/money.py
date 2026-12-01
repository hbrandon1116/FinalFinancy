"""Decimal helpers: 2-decimal money strings and ROUND_HALF_UP percentages."""

import json
from decimal import ROUND_HALF_UP, Decimal

from django.core.serializers.json import DjangoJSONEncoder

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
_CENT = Decimal("0.01")


def q2(value) -> Decimal:
    """Quantize to 2 decimals (ROUND_HALF_UP)."""
    return Decimal(value).quantize(_CENT, rounding=ROUND_HALF_UP)


def money(value) -> str:
    """Amount as the API string, always with exactly 2 decimals."""
    return format(q2(value), "f")


def percent_exact(numerator, denominator) -> Decimal:
    """Unrounded percentage; 0 when the denominator is not positive."""
    if not denominator or Decimal(denominator) <= 0:
        return Decimal("0")
    return Decimal(numerator) / Decimal(denominator) * HUNDRED


def percent(numerator, denominator) -> float:
    """Percentage rounded HALF_UP to 2 decimals, as a JSON number."""
    return float(q2(percent_exact(numerator, denominator)))


def to_jsonable(data):
    """Round-trip through JSON so the payload is storable in a JSONField."""
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))
