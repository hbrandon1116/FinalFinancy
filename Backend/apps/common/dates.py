"""Business-date helpers.

All accounting dates use ``America/Bogota``. Always call these helpers through
the module (``dates.business_today()``) so tests can patch them in one place.
"""

import calendar
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from django.utils import timezone

BOGOTA = ZoneInfo("America/Bogota")

_PERIOD_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def business_today() -> date:
    """Current accounting date in Bogotá (not the UTC date)."""
    return timezone.now().astimezone(BOGOTA).date()


def month_start(value: date) -> date:
    return value.replace(day=1)


def month_end(value: date) -> date:
    return value.replace(day=calendar.monthrange(value.year, value.month)[1])


def add_months(value: date, months: int) -> date:
    """Return the first day of the month ``months`` away from ``value``."""
    index = value.year * 12 + (value.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def parse_period(value: str) -> date:
    """Parse ``YYYY-MM`` into the first day of that month."""
    match = _PERIOD_RE.match(value or "")
    if not match:
        raise ValueError("El periodo debe tener el formato YYYY-MM.")
    return date(int(match.group(1)), int(match.group(2)), 1)


def format_period(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def iter_months(start: date, end: date):
    """Yield the first day of every calendar month touched by [start, end]."""
    current = month_start(start)
    last = month_start(end)
    while current <= last:
        yield current
        current = add_months(current, 1)


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()
