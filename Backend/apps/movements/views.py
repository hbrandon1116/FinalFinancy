"""Movement API views (api-contract.md §7)."""

from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.response import Response

from apps.common.idempotency import run_idempotent
from apps.common.mixins import ListWithExtraMixin
from apps.common.models import IdempotencyRecord
from apps.common.money import to_jsonable
from apps.common.permissions import IsActiveAccount

from . import selectors, services
from .models import Movement
from .serializers import (
    MovementCreateSerializer,
    MovementSerializer,
    MovementUpdateSerializer,
)


def idempotent_response(body, status_code, replayed):
    response = Response(body, status=status_code)
    if replayed:
        response["Idempotent-Replay"] = "true"
    return response


class MovementListCreateView(ListWithExtraMixin, ListCreateAPIView):
    """GET/POST /api/v1/movements/."""

    permission_classes = [IsActiveAccount]
    serializer_class = MovementSerializer
    extra_key = "totals"

    def get_queryset(self):
        return selectors.user_movements(self.request.user)

    def get_collection(self):
        filters = selectors.MovementFilterSerializer(
            data=self.request.query_params
        )
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        queryset = selectors.filter_movements(self.get_queryset(), params)
        self._ordering = params.get("ordering")
        return queryset

    def build_extra(self, queryset):
        return selectors.format_totals(selectors.aggregate_totals(queryset))

    def paginate_queryset(self, queryset):
        queryset = selectors.order_movements(
            queryset, getattr(self, "_ordering", None)
        )
        return super().paginate_queryset(queryset)

    def create(self, request, *args, **kwargs):
        def execute():
            serializer = MovementCreateSerializer(
                data=request.data, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            movement = services.create_income_expense(
                request.user, **serializer.validated_data
            )
            movement = selectors.user_movements(request.user).get(
                pk=movement.pk
            )
            return status.HTTP_201_CREATED, to_jsonable(
                MovementSerializer(movement).data
            )

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_INCOME_EXPENSE,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)


class MovementDetailView(RetrieveUpdateDestroyAPIView):
    """GET/PATCH/DELETE /api/v1/movements/{id}/."""

    permission_classes = [IsActiveAccount]
    serializer_class = MovementSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return selectors.user_movements(self.request.user)

    def update(self, request, *args, **kwargs):
        movement = self.get_object()
        serializer = MovementUpdateSerializer(
            movement,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            services.update_movement(movement, **serializer.validated_data)
        movement = self.get_queryset().get(pk=movement.pk)
        return Response(MovementSerializer(movement).data)

    def destroy(self, request, *args, **kwargs):
        movement = self.get_object()
        try:
            with transaction.atomic():
                services.delete_movement(movement)
        except Movement.DoesNotExist as exc:
            # Another request annulled it between get_object() and the lock.
            raise NotFound("El movimiento no existe.") from exc
        return Response(status=status.HTTP_204_NO_CONTENT)
