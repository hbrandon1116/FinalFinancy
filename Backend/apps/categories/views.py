"""Category API views (api-contract.md §6)."""

from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response

from apps.common.mixins import OwnedQuerysetMixin
from apps.common.permissions import IsActiveAccount

from . import services
from .models import Category
from .serializers import CategorySerializer

_ORDERING = {"name": "name", "-name": "-name"}


class CategoryListCreateView(OwnedQuerysetMixin, ListCreateAPIView):
    """GET/POST /api/v1/categories/."""

    permission_classes = [IsActiveAccount]
    serializer_class = CategorySerializer
    queryset = Category.objects.all()

    def get_queryset(self):
        queryset = super().get_queryset()
        params = self.request.query_params

        kind = params.get("kind")
        if kind in {Category.KIND_INCOME, Category.KIND_EXPENSE}:
            queryset = queryset.filter(kind=kind)
        search = (params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(name__icontains=search)

        ordering = _ORDERING.get(params.get("ordering", "name"), "name")
        return queryset.order_by(ordering, "id")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = services.create_category(
            request.user, **serializer.validated_data
        )
        return Response(
            self.get_serializer(category).data,
            status=status.HTTP_201_CREATED,
        )


class CategoryDetailView(OwnedQuerysetMixin, RetrieveUpdateDestroyAPIView):
    """GET/PATCH/DELETE /api/v1/categories/{id}/."""

    permission_classes = [IsActiveAccount]
    serializer_class = CategorySerializer
    queryset = Category.objects.all()
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def update(self, request, *args, **kwargs):
        category = self.get_object()
        serializer = self.get_serializer(
            category, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        category = services.update_category(
            category, **serializer.validated_data
        )
        return Response(self.get_serializer(category).data)

    def destroy(self, request, *args, **kwargs):
        services.delete_category(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)
