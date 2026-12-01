"""Serializer fields shared by the API."""

import datetime

from rest_framework import serializers


class UTCDateTimeField(serializers.DateTimeField):
    """Date-times are rendered in UTC (``...Z``), as api-contract.md §1.3 says.

    DRF would otherwise convert to the current Django timezone (Bogotá).
    """

    def default_timezone(self):
        return datetime.timezone.utc
