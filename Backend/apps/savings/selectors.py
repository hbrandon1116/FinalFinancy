"""Read-side queries for savings goals.

``saved_amount`` and ``contributions_count`` are annotated from the goal's
``savings_transfer`` movements; remaining, progress and status are derived from
them (business-rules.md §5). Nothing is stored.
"""

from decimal import Decimal

from django.db.models import Count, DecimalField, F, Max, Q, Sum, Value
from django.db.models.functions import Coalesce

from apps.common import dates
from apps.common.money import ZERO, money, percent
from apps.movements.models import Movement

from .models import SavingsFund, SavingsGoal

STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"
STATUS_EXPIRED = "expired"
STATUSES = (STATUS_IN_PROGRESS, STATUS_COMPLETED, STATUS_EXPIRED)

_TRANSFER = Q(
    movements__movement_type=Movement.TYPE_SAVINGS_TRANSFER,
    movements__voided_at__isnull=True,
)
_WITHDRAWAL = Q(
    movements__movement_type=Movement.TYPE_SAVINGS_WITHDRAWAL,
    movements__voided_at__isnull=True,
)
_FUND_MOVEMENT = Q(
    movements__movement_type__in=[
        Movement.TYPE_SAVINGS_TRANSFER,
        Movement.TYPE_SAVINGS_WITHDRAWAL,
    ],
    movements__voided_at__isnull=True,
)


def goals_queryset(user):
    return SavingsGoal.objects.filter(user=user).annotate(
        saved_amount=Coalesce(
            Sum("movements__amount", filter=_TRANSFER),
            Value(ZERO),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        ),
        contributions_count=Count("movements", filter=_TRANSFER),
    )


def get_goal(user, pk):
    """Annotated goal of ``user`` (active or archived) or ``DoesNotExist``."""
    return goals_queryset(user).get(pk=pk)


def filter_by_status(queryset, status, today):
    if status == STATUS_COMPLETED:
        return queryset.filter(saved_amount__gte=F("target_amount"))
    if status == STATUS_EXPIRED:
        return queryset.filter(
            saved_amount__lt=F("target_amount"), deadline__lt=today
        )
    if status == STATUS_IN_PROGRESS:
        return queryset.filter(
            saved_amount__lt=F("target_amount"), deadline__gte=today
        )
    return queryset


def goal_status(goal, today=None) -> str:
    today = today or dates.business_today()
    if goal.saved_amount >= goal.target_amount:
        return STATUS_COMPLETED
    if goal.deadline < today:
        return STATUS_EXPIRED
    return STATUS_IN_PROGRESS


def goal_remaining(goal) -> Decimal:
    return max(Decimal("0"), goal.target_amount - goal.saved_amount)


def goal_summary(goals, today=None) -> dict:
    """Aggregate block of GET /savings-goals/ over the filtered goals."""
    today = today or dates.business_today()
    goals = list(goals)
    counts = {status: 0 for status in STATUSES}
    for goal in goals:
        counts[goal_status(goal, today)] += 1
    return {
        "total_saved": money(sum((g.saved_amount for g in goals), ZERO)),
        "total_target": money(sum((g.target_amount for g in goals), ZERO)),
        "goals_in_progress": counts[STATUS_IN_PROGRESS],
        "goals_completed": counts[STATUS_COMPLETED],
        "goals_expired": counts[STATUS_EXPIRED],
        "goals_total": len(goals),
    }


def goal_progress_percent(goal) -> float:
    return percent(goal.saved_amount, goal.target_amount)


# ---------------------------------------------------------------------------
# Principal savings fund
# ---------------------------------------------------------------------------


def funds_queryset(user):
    """Annotated fund of ``user`` (balance and history always derived).

    ``balance`` is deliberately computed in ``fund_balance`` from the two
    annotated totals: contributions minus withdrawals. Voided movements never
    participate because the default Movement manager hides them.
    """
    return SavingsFund.objects.filter(user=user).annotate(
        total_contributed=Coalesce(
            Sum("movements__amount", filter=_TRANSFER),
            Value(ZERO),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        ),
        total_withdrawn=Coalesce(
            Sum("movements__amount", filter=_WITHDRAWAL),
            Value(ZERO),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        ),
        contributions_count=Count("movements", filter=_TRANSFER),
        withdrawals_count=Count("movements", filter=_WITHDRAWAL),
        last_contribution_date=Max(
            "movements__movement_date", filter=_TRANSFER
        ),
        last_withdrawal_date=Max(
            "movements__movement_date", filter=_WITHDRAWAL
        ),
        last_movement_date=Max(
            "movements__movement_date", filter=_FUND_MOVEMENT
        ),
    )


def get_fund(user):
    """The user's fund or ``None`` when it has not been initialized yet."""
    return funds_queryset(user).first()


def fund_balance(fund) -> Decimal:
    if fund is None:
        return ZERO
    return fund.total_contributed - fund.total_withdrawn
