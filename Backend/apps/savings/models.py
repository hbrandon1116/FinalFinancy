"""Savings models (database-design.md §4.5).

``SavingsGoal`` persists only ``target_amount``, ``deadline`` and
``archived_at``. The saved amount, remaining amount, progress and status are
always derived from the goal's ``savings_transfer`` movements, so they can never
go out of sync.

``SavingsFund`` is the user's principal savings fund: a single, goal-less
container whose balance is also derived from ``savings_transfer`` movements.
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.common.models import BaseModel

FUND_NAME = "Fondo principal de ahorro"


class SavingsGoal(BaseModel):
    user = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="savings_goals",
    )
    name = models.CharField(max_length=100)
    description = models.TextField(null=True, blank=True, max_length=2000)
    target_amount = models.DecimalField(max_digits=14, decimal_places=2)
    deadline = models.DateField()
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "savings_savingsgoal"
        verbose_name = "meta de ahorro"
        verbose_name_plural = "metas de ahorro"
        constraints = [
            models.CheckConstraint(
                condition=Q(target_amount__gt=0),
                name="savings_goal_target_positive",
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"^[^[:space:]].*[^[:space:]]$"),
                name="savings_goal_name_trimmed_min_length",
            ),
            models.UniqueConstraint(
                "user",
                Lower("name"),
                condition=Q(archived_at__isnull=True),
                name="savings_goal_user_name_lower_active_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "archived_at", "deadline"],
                name="savings_goal_user_state_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


class SavingsFund(BaseModel):
    """Principal savings fund: one per user, without target or deadline.

    The fund has no stored balance. It is the sum of its ``savings_transfer``
    movements, which keeps ``Movement`` as the single financial source of truth.
    """

    user = models.OneToOneField(
        "users.User",
        on_delete=models.PROTECT,
        related_name="savings_fund",
    )

    class Meta:
        db_table = "savings_savingsfund"
        verbose_name = "fondo principal de ahorro"
        verbose_name_plural = "fondos principales de ahorro"

    def __str__(self) -> str:
        return f"{FUND_NAME} de {self.user_id}"
