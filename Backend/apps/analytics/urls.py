"""Dashboard and report routes (api-contract.md §10, §11)."""

from django.urls import path

from .views import DashboardSummaryView, ReportsOverviewView

app_name = "analytics"

urlpatterns = [
    path(
        "dashboard/summary/",
        DashboardSummaryView.as_view(),
        name="dashboard-summary",
    ),
    path(
        "reports/overview/",
        ReportsOverviewView.as_view(),
        name="reports-overview",
    ),
]
