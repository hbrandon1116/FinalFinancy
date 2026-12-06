"""Savings goal API views (api-contract.md §9)."""

from django.core.exceptions import ObjectDoesNotExist
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView, ListCreateAPIView
from rest_framework.response import Response

from apps.common import dates
from apps.common.idempotency import run_idempotent
from apps.common.mixins import ListWithExtraMixin
from apps.common.models import IdempotencyRecord
from apps.common.money import to_jsonable
from apps.common.permissions import IsActiveAccount
from apps.movements.models import Movement
from apps.movements.selectors import order_movements, user_movements
from apps.movements.serializers import MovementSerializer
from apps.movements.views import idempotent_response

from . import selectors, services
from .serializers import (
    ContributionInputSerializer,
    SavingsGoalInputSerializer,
    SavingsGoalSerializer,
    fund_brief,
    fund_payload,
    goal_brief,
)


def _get_goal_or_404(user, pk):
    try:
        return selectors.get_goal(user, pk)
    except ObjectDoesNotExist as exc:
        raise NotFound("La meta de ahorro no existe.") from exc


def _truthy(value) -> bool:
    return str(value).lower() in {"1", "true", "yes", "on"}


class SavingsGoalListCreateView(ListWithExtraMixin, ListCreateAPIView):
    """GET/POST /api/v1/savings-goals/."""

    permission_classes = [IsActiveAccount]
    serializer_class = SavingsGoalSerializer

    def get_queryset(self):
        params = self.request.query_params
        queryset = selectors.goals_queryset(self.request.user)
        if not _truthy(params.get("include_archived", "false")):
            queryset = queryset.filter(archived_at__isnull=True)
        wanted = params.get("status")
        if wanted:
            if wanted not in selectors.STATUSES:
                from rest_framework.exceptions import ValidationError

                raise ValidationError(
                    {"status": ["Estado no válido."]}
                )
            queryset = selectors.filter_by_status(
                queryset, wanted, dates.business_today()
            )
        return queryset.order_by("deadline", "name", "id")

    def build_extra(self, queryset):
        return selectors.goal_summary(queryset)

    def create(self, request, *args, **kwargs):
        serializer = SavingsGoalInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        goal = services.create_goal(request.user, **serializer.validated_data)
        return Response(
            SavingsGoalSerializer(goal).data, status=status.HTTP_201_CREATED
        )


class SavingsGoalDetailView(GenericAPIView):
    """GET/PATCH/DELETE /api/v1/savings-goals/{id}/."""

    permission_classes = [IsActiveAccount]
    serializer_class = SavingsGoalSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get(self, request, pk):
        goal = _get_goal_or_404(request.user, pk)
        return Response(SavingsGoalSerializer(goal).data)

    def patch(self, request, pk):
        goal = _get_goal_or_404(request.user, pk)
        serializer = SavingsGoalInputSerializer(
            goal, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        goal = services.update_goal(goal, **serializer.validated_data)
        return Response(SavingsGoalSerializer(goal).data)

    def delete(self, request, pk):
        goal = _get_goal_or_404(request.user, pk)
        services.archive_goal(goal)
        return Response(status=status.HTTP_204_NO_CONTENT)


class GoalContributionsView(GenericAPIView):
    """GET/POST /api/v1/savings-goals/{id}/contributions/."""

    permission_classes = [IsActiveAccount]
    serializer_class = MovementSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get(self, request, pk):
        goal = _get_goal_or_404(request.user, pk)
        params = request.query_params
        queryset = user_movements(request.user).filter(
            savings_goal_id=goal.pk,
            movement_type=Movement.TYPE_SAVINGS_TRANSFER,
        )

        from apps.movements.selectors import MovementFilterSerializer

        filters = MovementFilterSerializer(
            data={
                key: params[key]
                for key in ("date_from", "date_to", "ordering")
                if key in params
            }
        )
        filters.is_valid(raise_exception=True)
        data = filters.validated_data
        if "date_from" in data:
            queryset = queryset.filter(movement_date__gte=data["date_from"])
        if "date_to" in data:
            queryset = queryset.filter(movement_date__lte=data["date_to"])
        queryset = order_movements(queryset, data.get("ordering"))

        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(
            MovementSerializer(page, many=True).data
        )

    def post(self, request, pk):
        def execute():
            goal = _get_goal_or_404(request.user, pk)
            serializer = ContributionInputSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            movement, goal = services.contribute(
                request.user, goal, **serializer.validated_data
            )
            movement = user_movements(request.user).get(pk=movement.pk)
            body = {
                "movement": MovementSerializer(movement).data,
                "goal": goal_brief(goal),
            }
            return status.HTTP_201_CREATED, to_jsonable(body)

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_SAVINGS_TRANSFER,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)


class SavingsFundView(GenericAPIView):
    """GET/POST /api/v1/savings-fund/.

    GET returns the fund or its zeroed uninitialized representation. POST
    initializes it idempotently: ``201`` the first time and ``200`` afterwards.
    """

    permission_classes = [IsActiveAccount]
    http_method_names = ["get", "post", "head", "options"]

    def get(self, request):
        return Response(fund_payload(selectors.get_fund(request.user)))

    def post(self, request):
        _, created = services.initialize_fund(request.user)
        return Response(
            fund_payload(selectors.get_fund(request.user)),
            status=(
                status.HTTP_201_CREATED if created else status.HTTP_200_OK
            ),
        )


class FundContributionsView(GenericAPIView):
    """GET/POST /api/v1/savings-fund/contributions/.

    The principal fund is independent from goals; its contributions are still
    ordinary ``savings_transfer`` movements, never expenses.
    """

    permission_classes = [IsActiveAccount]
    serializer_class = MovementSerializer
    http_method_names = ["get", "post", "head", "options"]

    def _history(self, request):
        fund = selectors.get_fund(request.user)
        if fund is None:
            return user_movements(request.user).none()
        return user_movements(request.user).filter(
            savings_fund_id=fund.pk,
            movement_type=Movement.TYPE_SAVINGS_TRANSFER,
        )

    def get(self, request):
        queryset = self._history(request)
        params = request.query_params

        from apps.movements.selectors import MovementFilterSerializer

        filters = MovementFilterSerializer(
            data={
                key: params[key]
                for key in ("date_from", "date_to", "ordering")
                if key in params
            }
        )
        filters.is_valid(raise_exception=True)
        data = filters.validated_data
        if "date_from" in data:
            queryset = queryset.filter(movement_date__gte=data["date_from"])
        if "date_to" in data:
            queryset = queryset.filter(movement_date__lte=data["date_to"])
        queryset = order_movements(queryset, data.get("ordering"))

        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(
            MovementSerializer(page, many=True).data
        )

    def post(self, request):
        def execute():
            serializer = ContributionInputSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            movement, fund = services.contribute_to_fund(
                request.user, **serializer.validated_data
            )
            movement = user_movements(request.user).get(pk=movement.pk)
            body = {
                "movement": MovementSerializer(movement).data,
                "fund": fund_brief(fund),
            }
            return status.HTTP_201_CREATED, to_jsonable(body)

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_SAVINGS_TRANSFER,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)
