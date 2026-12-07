"""Movement domain services.

``persist_movement`` is the single place a Movement row is created; the
income/expense endpoint, savings contributions and fund withdrawals all
delegate to it (no duplicated persistence logic, no separate contributions or
withdrawals table).

Deletion is logical: ``void_movement`` sets ``voided_at`` instead of removing
the row. This keeps the audit trail and makes the financial effect disappear
from every aggregate because ``Movement.objects`` only exposes active rows.
"""

from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.common import dates
from apps.common.exceptions import (
    FundCorrectionBlocked,
    WithdrawalImmutable,
)
from apps.common.money import ZERO

from .models import Movement

_DEC = DecimalField(max_digits=16, decimal_places=2)


def _lock_fund(movement):
    """Serialize fund mutations with withdrawals (same row-level lock)."""
    if movement.savings_fund_id is None:
        return
    from apps.savings.models import SavingsFund

    SavingsFund.objects.select_for_update().get(pk=movement.savings_fund_id)


def _active_fund_balance(fund_id) -> Decimal:
    data = Movement.objects.filter(savings_fund_id=fund_id).aggregate(
        contributed=Coalesce(
            Sum(
                "amount",
                filter=Q(movement_type=Movement.TYPE_SAVINGS_TRANSFER),
            ),
            Value(ZERO),
            output_field=_DEC,
        ),
        withdrawn=Coalesce(
            Sum(
                "amount",
                filter=Q(movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL),
            ),
            Value(ZERO),
            output_field=_DEC,
        ),
    )
    return data["contributed"] - data["withdrawn"]


def persist_movement(
    *,
    user,
    movement_type,
    amount,
    description,
    movement_date=None,
    category=None,
    savings_goal=None,
    savings_fund=None,
) -> Movement:
    return Movement.objects.create(
        user=user,
        movement_type=movement_type,
        amount=amount,
        description=description,
        movement_date=movement_date or dates.business_today(),
        category=category,
        savings_goal=savings_goal,
        savings_fund=savings_fund,
    )


def create_income_expense(
    user, *, movement_type, amount, description, category, movement_date=None
) -> Movement:
    return persist_movement(
        user=user,
        movement_type=movement_type,
        amount=amount,
        description=description,
        movement_date=movement_date,
        category=category,
    )


def create_savings_transfer(
    user,
    goal=None,
    *,
    fund=None,
    amount,
    movement_date=None,
    description=None,
) -> Movement:
    """Create a transfer linked to exactly one savings target (goal or fund)."""
    if (goal is None) == (fund is None):
        raise ValueError("La transferencia debe tener una meta o un fondo.")
    if goal is not None:
        default_description = f"Aporte a {goal.name}"
    else:
        default_description = "Aporte al fondo principal de ahorro"
    return persist_movement(
        user=user,
        movement_type=Movement.TYPE_SAVINGS_TRANSFER,
        amount=amount,
        description=description or default_description,
        movement_date=movement_date,
        savings_goal=goal,
        savings_fund=fund,
    )


def create_savings_withdrawal(
    user,
    *,
    fund,
    amount,
    description,
    movement_date=None,
) -> Movement:
    """Create a withdrawal from the principal fund (never income/expense)."""
    return persist_movement(
        user=user,
        movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
        amount=amount,
        description=description,
        movement_date=movement_date,
        savings_fund=fund,
    )


def void_fund_transfer(movement: Movement) -> Movement:
    """Annull an active fund contribution and return the refreshed row.

    The fund row is locked for the whole check+update. If withdrawals have
    consumed part of the contribution, annulling it could leave a negative
    fund balance, so the operation is rejected instead of hiding the problem.
    """
    if movement.savings_fund_id is None:
        raise ValueError("El movimiento no pertenece a un fondo.")
    if movement.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
        raise WithdrawalImmutable()
    with transaction.atomic():
        _lock_fund(movement)
        current = Movement.objects.select_for_update().get(pk=movement.pk)
        if current.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
            raise WithdrawalImmutable()
        balance = _active_fund_balance(current.savings_fund_id)
        if balance - current.amount < 0:
            raise FundCorrectionBlocked()
        current.voided_at = timezone.now()
        current.save(update_fields=["voided_at", "updated_at"])
    return current


def update_movement(movement: Movement, **fields) -> Movement:
    if movement.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
        raise WithdrawalImmutable()
    if movement.savings_fund_id is None:
        for attr, value in fields.items():
            setattr(movement, attr, value)
        movement.save()
        return movement

    with transaction.atomic():
        # A fund transfer changes the fund balance. Lock the fund row so a
        # concurrent withdrawal cannot validate against a stale balance.
        _lock_fund(movement)
        current = Movement.objects.select_for_update().get(pk=movement.pk)
        if current.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
            raise WithdrawalImmutable()
        new_amount = fields.get("amount", current.amount)
        balance = _active_fund_balance(current.savings_fund_id)
        if balance - current.amount + new_amount < 0:
            raise FundCorrectionBlocked()
        for attr, value in fields.items():
            setattr(current, attr, value)
        current.save()
    return current


def delete_movement(movement: Movement) -> None:
    """Annull a movement without deleting its audit row.

    Fund withdrawals are append-only. A fund contribution is annulled under the
    same row lock used by withdrawals, so deleting the contribution and
    withdrawing at the same time cannot drive the fund below zero.
    """
    if movement.movement_type == Movement.TYPE_SAVINGS_WITHDRAWAL:
        raise WithdrawalImmutable()
    if movement.savings_fund_id is not None:
        void_fund_transfer(movement)
        return
    movement.voided_at = timezone.now()
    movement.save(update_fields=["voided_at", "updated_at"])
