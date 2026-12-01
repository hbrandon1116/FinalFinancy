"""Budget routes (api-contract.md §8)."""

from django.urls import path

from .views import BudgetDetailView, BudgetListCreateView

app_name = "budgets"

urlpatterns = [
    path("budgets/", BudgetListCreateView.as_view(), name="budget-list"),
    path(
        "budgets/<uuid:pk>/",
        BudgetDetailView.as_view(),
        name="budget-detail",
    ),
]
