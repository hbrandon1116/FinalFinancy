"""Savings goal domain services."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.common.exceptions import ArchivedGoal, DuplicateResource
from apps.movements import services as movement_services

from . import selectors
from .models import SavingsGoal

DUPLICATE_MESSAGE = "Ya existe una meta activa con ese nombre."


def _name_taken(user, name, exclude_pk=None) -> bool:
    queryset = SavingsGoal.objects.filter(
        user=user, name__iexact=name, archived_at__isnull=True
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def create_goal(user, *, name, target_amount, deadline, description=None):
    if _name_taken(user, name):
        raise DuplicateResource(DUPLICATE_MESSAGE)
    try:
        with transaction.atomic():
            goal = SavingsGoal.objects.create(
                user=user,
                name=name,
                description=description,
                target_amount=target_amount,
                deadline=deadline,
            )
    except IntegrityError as exc:
        raise DuplicateResource(DUPLICATE_MESSAGE) from exc
    return selectors.get_goal(user, goal.pk)


def update_goal(goal, **fields):
    """Edit an active goal; an archived goal is read-only (409)."""
    if goal.archived_at is not None:
        raise ArchivedGoal("La meta está archivada y es de solo lectura.")
    new_name = fields.get("name")
    if new_name is not None and _name_taken(goal.user, new_name, goal.pk):
        raise DuplicateResource(DUPLICATE_MESSAGE)
    for attr, value in fields.items():
        setattr(goal, attr, value)
    try:
        with transaction.atomic():
            goal.save()
    except IntegrityError as exc:
        raise DuplicateResource(DUPLICATE_MESSAGE) from exc
    return selectors.get_goal(goal.user, goal.pk)


def archive_goal(goal):
    """Soft delete. Idempotent: archiving an archived goal changes nothing."""
    if goal.archived_at is None:
        goal.archived_at = timezone.now()
        goal.save(update_fields=["archived_at", "updated_at"])


def contribute(user, goal, *, amount, movement_date=None, description=None):
    """Create a ``savings_transfer`` and return ``(movement, refreshed goal)``."""
    if goal.archived_at is not None:
        raise ArchivedGoal("No se puede aportar a una meta archivada.")
    movement = movement_services.create_savings_transfer(
        user,
        goal,
        amount=amount,
        movement_date=movement_date,
        description=description,
    )
    return movement, selectors.get_goal(user, goal.pk)
