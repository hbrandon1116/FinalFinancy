"""Savings routes (api-contract.md §9)."""

from django.urls import path

from .views import (
    FundContributionDetailView,
    FundContributionsView,
    FundMovementsView,
    FundWithdrawalsView,
    GoalContributionsView,
    SavingsFundView,
    SavingsGoalDetailView,
    SavingsGoalListCreateView,
)

app_name = "savings"

urlpatterns = [
    path(
        "savings-goals/",
        SavingsGoalListCreateView.as_view(),
        name="goal-list",
    ),
    path(
        "savings-goals/<uuid:pk>/",
        SavingsGoalDetailView.as_view(),
        name="goal-detail",
    ),
    path(
        "savings-goals/<uuid:pk>/contributions/",
        GoalContributionsView.as_view(),
        name="goal-contributions",
    ),
    path(
        "savings-fund/",
        SavingsFundView.as_view(),
        name="fund",
    ),
    path(
        "savings-fund/contributions/",
        FundContributionsView.as_view(),
        name="fund-contributions",
    ),
    path(
        "savings-fund/contributions/<uuid:pk>/",
        FundContributionDetailView.as_view(),
        name="fund-contribution-detail",
    ),
    path(
        "savings-fund/movements/",
        FundMovementsView.as_view(),
        name="fund-movements",
    ),
    path(
        "savings-fund/withdrawals/",
        FundWithdrawalsView.as_view(),
        name="fund-withdrawals",
    ),
]
