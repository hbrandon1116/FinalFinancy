"""Savings goal and principal-fund domain services."""

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.common.exceptions import (
    ArchivedGoal,
    DuplicateResource,
    InsufficientFunds,
)
from apps.movements import services as movement_services
from apps.movements.models import Movement

from . import selectors
from .models import SavingsFund, SavingsGoal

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


def initialize_fund(user):
    """Return ``(fund, created)``, creating the user's single fund if needed.

    The ``OneToOneField`` unique constraint arbitrates concurrent requests: the
    loser re-reads the committed row instead of creating a second fund.
    """
    try:
        return SavingsFund.objects.get_or_create(user=user)
    except IntegrityError:
        return SavingsFund.objects.get(user=user), False


def contribute_to_fund(
    user, *, amount, movement_date=None, description=None
):
    """Create a ``savings_transfer`` into the principal fund.

    Returns ``(movement, refreshed fund)``. The fund is initialized lazily so a
    first contribution can never leave a movement without its fund.
    """
    fund, _ = initialize_fund(user)
    movement = movement_services.create_savings_transfer(
        user,
        fund=fund,
        amount=amount,
        movement_date=movement_date,
        description=description,
    )
    return movement, selectors.get_fund(user)


def withdraw_from_fund(
    user, *, amount, description, movement_date=None
):
    """Withdraw money from the principal fund.

    The fund row is locked while the balance is validated and the movement is
    inserted. Two concurrent withdrawals therefore serialize and the second
    one sees the balance left by the first, preventing overdrafts.
    """
    with transaction.atomic():
        fund, _ = initialize_fund(user)
        fund = SavingsFund.objects.select_for_update().get(pk=fund.pk)
        balance = selectors.fund_balance(selectors.get_fund(user))
        if amount > balance:
            raise InsufficientFunds()
        movement = movement_services.create_savings_withdrawal(
            user,
            fund=fund,
            amount=amount,
            description=description,
            movement_date=movement_date,
        )
    return movement, selectors.get_fund(user)


def void_fund_contribution(user, contribution_id):
    """Annull one of the user's fund contributions (never a withdrawal).

    The row is soft-deleted and remains auditable. The operation is atomic and
    user-scoped; a second attempt (or another user's id) is reported as 404.
    """
    movement = Movement.objects.filter(
        pk=contribution_id,
        user=user,
        savings_fund__user=user,
        movement_type=Movement.TYPE_SAVINGS_TRANSFER,
    ).first()
    if movement is None:
        raise NotFound("El aporte al fondo no existe.")
    try:
        return movement_services.void_fund_transfer(movement)
    except Movement.DoesNotExist as exc:
        raise NotFound("El aporte al fondo no existe.") from exc
