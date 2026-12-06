"""Movement model (database-design.md §4.3).

Single source of truth for dashboard, budgets, goals, the principal fund and
reports. The shape CHECK guarantees at database level that a
``savings_transfer`` has no category, so it can never enter a budget or the
expense totals. A transfer belongs to exactly one savings target: a goal or the
principal fund.
"""

from django.db import models
from django.db.models import Q

from apps.common.models import BaseModel


class Movement(BaseModel):
    TYPE_INCOME = "income"
    TYPE_EXPENSE = "expense"
    TYPE_SAVINGS_TRANSFER = "savings_transfer"
    TYPE_CHOICES = [
        (TYPE_INCOME, "Ingreso"),
        (TYPE_EXPENSE, "Gasto"),
        (TYPE_SAVINGS_TRANSFER, "Transferencia a ahorro"),
    ]

    user = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="movements",
    )
    category = models.ForeignKey(
        "categories.Category",
        on_delete=models.PROTECT,
        related_name="movements",
        null=True,
        blank=True,
    )
    savings_goal = models.ForeignKey(
        "savings.SavingsGoal",
        on_delete=models.PROTECT,
        related_name="movements",
        null=True,
        blank=True,
    )
    savings_fund = models.ForeignKey(
        "savings.SavingsFund",
        on_delete=models.PROTECT,
        related_name="movements",
        null=True,
        blank=True,
    )
    movement_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=255)
    movement_date = models.DateField()

    class Meta:
        db_table = "movements_movement"
        verbose_name = "movimiento"
        verbose_name_plural = "movimientos"
        ordering = ["-movement_date", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    movement_type__in=["income", "expense", "savings_transfer"]
                ),
                name="movements_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="movements_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(movement_type__in=["income", "expense"])
                    & Q(category__isnull=False)
                    & Q(savings_goal__isnull=True)
                    & Q(savings_fund__isnull=True)
                )
                | (
                    Q(movement_type="savings_transfer")
                    & Q(category__isnull=True)
                    & (
                        (
                            Q(savings_goal__isnull=False)
                            & Q(savings_fund__isnull=True)
                        )
                        | (
                            Q(savings_goal__isnull=True)
                            & Q(savings_fund__isnull=False)
                        )
                    )
                ),
                name="movements_shape_valid",
            ),
            models.CheckConstraint(
                condition=Q(description__regex=r"^[^[:space:]].*[^[:space:]]$"),
                name="movements_description_trimmed_min_length",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-movement_date", "-created_at"],
                name="mov_user_date_idx",
            ),
            models.Index(
                fields=["user", "movement_type", "movement_date"],
                name="mov_user_type_date_idx",
            ),
            models.Index(
                fields=["user", "category", "movement_date"],
                name="mov_user_cat_date_idx",
            ),
            models.Index(
                fields=["savings_goal", "movement_date"],
                name="mov_goal_date_idx",
            ),
            models.Index(
                fields=["user", "savings_goal"],
                name="mov_user_goal_idx",
            ),
            models.Index(
                fields=["savings_fund", "movement_date"],
                name="mov_fund_date_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.movement_type} {self.amount} ({self.movement_date})"
