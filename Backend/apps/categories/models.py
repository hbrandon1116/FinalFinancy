"""Category model (database-design.md §4.2).

Private per-user catalog. ``kind`` is immutable; income categories can never
carry a 50/30/20 group. Movements and budgets reference categories with
``PROTECT`` so a category in use cannot be deleted.
"""

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.common.models import BaseModel


class Category(BaseModel):
    KIND_INCOME = "income"
    KIND_EXPENSE = "expense"
    KIND_CHOICES = [
        (KIND_INCOME, "Ingreso"),
        (KIND_EXPENSE, "Gasto"),
    ]

    GROUP_NEEDS = "needs"
    GROUP_WANTS = "wants"
    GROUP_CHOICES = [
        (GROUP_NEEDS, "Necesidades"),
        (GROUP_WANTS, "Deseos"),
    ]

    user = models.ForeignKey(
        "users.User",
        on_delete=models.PROTECT,
        related_name="categories",
    )
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    rule_503020_group = models.CharField(
        max_length=10,
        choices=GROUP_CHOICES,
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "categories_category"
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                "user",
                "kind",
                Lower("name"),
                name="categories_user_kind_name_lower_uniq",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["income", "expense"]),
                name="categories_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(rule_503020_group__isnull=True)
                | Q(rule_503020_group__in=["needs", "wants"]),
                name="categories_group_valid",
            ),
            models.CheckConstraint(
                condition=Q(kind="expense") | Q(rule_503020_group__isnull=True),
                name="categories_income_without_group",
            ),
            models.CheckConstraint(
                condition=Q(name__regex=r"^[^[:space:]].*[^[:space:]]$"),
                name="categories_name_trimmed_min_length",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "kind"], name="categories_user_kind_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.kind})"
