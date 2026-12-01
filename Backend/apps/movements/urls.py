"""Movement routes (api-contract.md §7)."""

from django.urls import path

from .views import MovementDetailView, MovementListCreateView

app_name = "movements"

urlpatterns = [
    path("movements/", MovementListCreateView.as_view(), name="movement-list"),
    path(
        "movements/<uuid:pk>/",
        MovementDetailView.as_view(),
        name="movement-detail",
    ),
]
