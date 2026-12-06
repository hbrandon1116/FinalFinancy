"""Movement domain services.

``persist_movement`` is the single place a Movement row is created; both the
income/expense endpoint and the savings contribution endpoint delegate to it
(no duplicated persistence logic, no separate contributions table).
"""

from apps.common import dates

from .models import Movement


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


def update_movement(movement: Movement, **fields) -> Movement:
    for attr, value in fields.items():
        setattr(movement, attr, value)
    movement.save()
    return movement


def delete_movement(movement: Movement) -> None:
    movement.delete()
