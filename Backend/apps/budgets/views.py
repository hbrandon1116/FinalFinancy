"""Budget API views (api-contract.md §8)."""

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response

from apps.common import dates
from apps.common.permissions import IsActiveAccount

from . import selectors, services
from .serializers import (
    BudgetCreateSerializer,
    BudgetSerializer,
    BudgetUpdateSerializer,
)


def _get_budget_or_404(user, pk):
    from django.core.exceptions import ObjectDoesNotExist
    from rest_framework.exceptions import NotFound

    try:
        budget = selectors.budgets_queryset(user).get(pk=pk)
    except ObjectDoesNotExist as exc:
        raise NotFound("El presupuesto no existe.") from exc
    return selectors.attach_spent([budget])[0]


class BudgetListCreateView(GenericAPIView):
    """GET/POST /api/v1/budgets/."""

    permission_classes = [IsActiveAccount]
    serializer_class = BudgetSerializer
    http_method_names = ["get", "post", "head", "options"]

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

        queryset = selectors.budgets_queryset(request.user).filter(
            period_start=period_start
        )
        category = params.get("category")
        if category:
            try:
                import uuid

                uuid.UUID(category)
            except ValueError as exc:
                raise ValidationError(
                    {"category": ["Debe ser un UUID válido."]}
                ) from exc
            queryset = queryset.filter(category_id=category)

        budgets = selectors.attach_spent(
            queryset.order_by("category__name", "id")
        )
        page = self.paginate_queryset(budgets)
        response = self.get_paginated_response(
            BudgetSerializer(page, many=True).data
        )
        response.data["summary"] = selectors.budget_summary(
            budgets, period_start
        )
        return response

    def post(self, request):
        serializer = BudgetCreateSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        budget = services.create_budget(
            request.user, **serializer.validated_data
        )
        return Response(
            BudgetSerializer(budget).data, status=status.HTTP_201_CREATED
        )


class BudgetDetailView(GenericAPIView):
    """GET/PATCH/DELETE /api/v1/budgets/{id}/."""

    permission_classes = [IsActiveAccount]
    serializer_class = BudgetSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get(self, request, pk):
        return Response(
            BudgetSerializer(_get_budget_or_404(request.user, pk)).data
        )

    def patch(self, request, pk):
        budget = _get_budget_or_404(request.user, pk)
        serializer = BudgetUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        budget = services.update_budget(budget, **serializer.validated_data)
        return Response(BudgetSerializer(budget).data)

    def delete(self, request, pk):
        services.delete_budget(_get_budget_or_404(request.user, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)
