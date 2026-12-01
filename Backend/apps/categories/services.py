"""Category domain services."""

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.common.exceptions import DuplicateResource, ResourceInUse

from .models import Category

# database-design.md §4.2.1 — copied for every user at registration.
DEFAULT_CATEGORIES = [
    ("income", "Salario", None),
    ("income", "Trabajo independiente", None),
    ("income", "Inversiones", None),
    ("income", "Ventas", None),
    ("income", "Otros ingresos", None),
    ("expense", "Alimentación", "needs"),
    ("expense", "Transporte", "needs"),
    ("expense", "Vivienda", "needs"),
    ("expense", "Servicios", "needs"),
    ("expense", "Entretenimiento", "wants"),
    ("expense", "Salud", "needs"),
    ("expense", "Educación", "needs"),
    ("expense", "Otros gastos", "wants"),
]


def create_default_categories(user):
    """Create the default catalog for ``user`` (call inside a transaction)."""
    return Category.objects.bulk_create(
        [
            Category(
                user=user,
                kind=kind,
                name=name,
                rule_503020_group=group,
            )
            for kind, name, group in DEFAULT_CATEGORIES
        ]
    )


def create_category(user, *, name, kind, rule_503020_group=None):
    try:
        with transaction.atomic():
            return Category.objects.create(
                user=user,
                name=name,
                kind=kind,
                rule_503020_group=rule_503020_group,
            )
    except IntegrityError as exc:
        raise DuplicateResource(
            "Ya existe una categoría con ese nombre y tipo."
        ) from exc


def update_category(category, **fields):
    for attr, value in fields.items():
        setattr(category, attr, value)
    try:
        with transaction.atomic():
            category.save()
    except IntegrityError as exc:
        raise DuplicateResource(
            "Ya existe una categoría con ese nombre y tipo."
        ) from exc
    return category


def delete_category(category):
    try:
        with transaction.atomic():
            category.delete()
    except ProtectedError as exc:
        raise ResourceInUse(
            "La categoría tiene movimientos o presupuestos y no puede "
            "eliminarse."
        ) from exc
