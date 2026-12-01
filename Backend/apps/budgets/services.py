"""Budget domain services."""

from django.db import IntegrityError, transaction

from apps.common.exceptions import DuplicateResource

from . import selectors
from .models import Budget

DUPLICATE_MESSAGE = (
    "Ya existe un presupuesto para esa categoría en ese periodo."
)


def _duplicate_exists(user, category_id, period_start, exclude_pk=None):
    queryset = Budget.objects.filter(
        user=user, category_id=category_id, period_start=period_start
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def _reload(budget):
    return selectors.attach_spent(
        [selectors.budgets_queryset(budget.user).get(pk=budget.pk)]
    )[0]


def create_budget(user, *, category, period_start, limit_amount):
    if _duplicate_exists(user, category.pk, period_start):
        raise DuplicateResource(DUPLICATE_MESSAGE)
    try:
        with transaction.atomic():
            budget = Budget.objects.create(
                user=user,
                category=category,
                period_start=period_start,
                limit_amount=limit_amount,
            )
    except IntegrityError as exc:
        raise DuplicateResource(DUPLICATE_MESSAGE) from exc
    return _reload(budget)


def update_budget(budget, **fields):
    period_start = fields.get("period_start", budget.period_start)
    if _duplicate_exists(
        budget.user, budget.category_id, period_start, exclude_pk=budget.pk
    ):
        raise DuplicateResource(DUPLICATE_MESSAGE)
    for attr, value in fields.items():
        setattr(budget, attr, value)
    try:
        with transaction.atomic():
            budget.save()
    except IntegrityError as exc:
        raise DuplicateResource(DUPLICATE_MESSAGE) from exc
    return _reload(budget)


def delete_budget(budget):
    budget.delete()
