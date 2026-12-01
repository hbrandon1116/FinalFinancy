"""Budget model (database-design.md §4.4).

Monthly spending limit for an expense category. The month is stored as its first
day (``period_start``); the API exposes it as ``YYYY-MM``.
"""

from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class Budget(BaseModel):
    user = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="budgets",
    )
    category = models.ForeignKey(
        "categories.Category",
        on_delete=models.PROTECT,
        related_name="budgets",
    )
    period_start = models.DateField()
    limit_amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        db_table = "budgets_budget"
        verbose_name = "presupuesto"
        verbose_name_plural = "presupuestos"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "category", "period_start"],
                name="budgets_user_category_period_uniq",
            ),
            models.CheckConstraint(
                condition=Q(limit_amount__gt=0),
                name="budgets_limit_positive",
            ),
            models.CheckConstraint(
                condition=Q(period_start__day=1),
                name="budgets_period_first_day",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "period_start"],
                name="budgets_user_period_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.category_id} {self.period_start:%Y-%m}"
