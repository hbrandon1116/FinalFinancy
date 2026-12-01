"""Category routes (api-contract.md §6)."""

from django.urls import path

from .views import CategoryDetailView, CategoryListCreateView

app_name = "categories"

urlpatterns = [
    path("categories/", CategoryListCreateView.as_view(), name="category-list"),
    path(
        "categories/<uuid:pk>/",
        CategoryDetailView.as_view(),
        name="category-detail",
    ),
]
