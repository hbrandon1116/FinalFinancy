"""Calendar-month coverage calculations.

All dates are business dates in America/Bogota. This module is pure (no DB).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class CoveragePeriod:
    start: date
    end: date
    anchor_day: int


def last_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def anchor_date(year: int, month: int, anchor_day: int) -> date:
    """Return anchor day clamped to the last day of the target month."""
    if anchor_day < 1 or anchor_day > 31:
        raise ValueError("El ancla debe estar entre 1 y 31.")
    return date(year, month, min(anchor_day, last_day(year, month)))


def next_month(year: int, month: int) -> tuple[int, int]:
    if month == 12:
        return year + 1, 1
    return year, month + 1


def period_end(start: date, anchor_day: int) -> date:
    """Inclusive end date: day before the next anchor date."""
    year, month = next_month(start.year, start.month)
    return anchor_date(year, month, anchor_day) - timedelta(days=1)


def calculate_period(
    *,
    approval_date: date,
    coverage_end: date | None,
    billing_anchor_day: int | None,
) -> CoveragePeriod:
    """Calculate the next coverage period for an approved payment.

    Rules (BR-SUB-029..040):
    - No coverage (first payment): starts on approval date, anchor = approval day.
    - Early/same-day renewal (approval <= coverage_end): starts day after current end,
      anchor preserved.
    - Late renewal (approval > coverage_end): starts on approval date, anchor resets.
    """
    if coverage_end is None:
        start = approval_date
        anchor = approval_date.day
    elif approval_date <= coverage_end:
        start = coverage_end + timedelta(days=1)
        anchor = billing_anchor_day or start.day
    else:
        start = approval_date
        anchor = approval_date.day

    end = period_end(start, anchor)
    if end < start:
        raise ValueError("El periodo calculado es inválido.")
    return CoveragePeriod(start=start, end=end, anchor_day=anchor)
