"""Dashboard and report views (api-contract.md §10, §11)."""

from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common import dates
from apps.common.permissions import IsActiveAccount

from . import services


def _query_date(params, name):
    raw = params.get(name)
    if raw is None or raw == "":
        return None
    try:
        return dates.parse_date(raw)
    except ValueError as exc:
        raise ValidationError(
            {name: ["La fecha debe tener el formato YYYY-MM-DD."]}
        ) from exc


class DashboardSummaryView(APIView):
    """GET /api/v1/dashboard/summary/."""

    permission_classes = [IsActiveAccount]

    def get(self, request):
        params = request.query_params

        raw_period = params.get("period")
        if raw_period:
            try:
                period_start = dates.parse_period(raw_period)
            except ValueError as exc:
                raise ValidationError({"period": [str(exc)]}) from exc
        else:
            period_start = dates.month_start(dates.business_today())

        raw_limit = params.get("recent_limit", "5")
        try:
            recent_limit = int(raw_limit)
        except ValueError as exc:
            raise ValidationError(
                {"recent_limit": ["Debe ser un entero entre 1 y 20."]}
            ) from exc
        if not 1 <= recent_limit <= 20:
            raise ValidationError(
                {"recent_limit": ["Debe ser un entero entre 1 y 20."]}
            )

        return Response(
            services.dashboard_summary(
                request.user,
                period_start=period_start,
                recent_limit=recent_limit,
            )
        )


class ReportsOverviewView(APIView):
    """GET /api/v1/reports/overview/."""

    permission_classes = [IsActiveAccount]

    def get(self, request):
        params = request.query_params
        preset = params.get("period") or "current_month"
        start, end = services.resolve_preset(
            preset,
            today=dates.business_today(),
            date_from=_query_date(params, "from"),
            date_to=_query_date(params, "to"),
        )
        return Response(
            services.reports_overview(
                request.user, preset=preset, start=start, end=end
            )
        )
