"""Subscription domain models.

This module defines the data structures for plans, subscriptions, manual
payments, extensions, events and module configuration. Business rules that
require service-level orchestration (coverage calculation, approvals,
idempotent bootstrap) are implemented in later phases.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Length

from apps.common.models import BaseModel, UUIDModel


class SubscriptionPlan(BaseModel):
    """Versioned monthly plan. Only one plan is active at a time."""

    class Currency(models.TextChoices):
        COP = "COP", "COP"

    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.COP,
    )
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=255, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="created_subscription_plans",
    )

    class Meta:
        db_table = "subscriptions_subscriptionplan"
        verbose_name = "plan de suscripción"
        verbose_name_plural = "planes de suscripción"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="subscriptions_plan_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(currency="COP"),
                name="subscriptions_plan_currency_cop",
            ),
            models.UniqueConstraint(
                fields=["is_active"],
                condition=Q(is_active=True),
                name="subscriptions_one_active_plan",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount} {self.currency} ({'activo' if self.is_active else 'inactivo'})"


class SubscriptionConfiguration(models.Model):
    """Singleton configuration for manual payment instructions."""

    id = models.SmallIntegerField(primary_key=True, default=1)
    nequi_number = models.CharField(max_length=30, default="", blank=True)
    nequi_holder_name = models.CharField(max_length=150, default="", blank=True)
    cash_instructions = models.TextField(max_length=2000, default="", blank=True)
    general_instructions = models.TextField(max_length=2000, default="", blank=True)
    support_contact = models.CharField(max_length=254, default="", blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_subscription_configurations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "subscriptions_subscriptionconfiguration"
        verbose_name = "configuración de suscripciones"
        verbose_name_plural = "configuraciones de suscripciones"
        constraints = [
            models.CheckConstraint(
                condition=Q(id=1),
                name="subscriptions_config_singleton_id",
            ),
        ]

    def __str__(self) -> str:
        return "Configuración de suscripciones"

    @property
    def is_configured(self) -> bool:
        return bool(
            self.nequi_number.strip()
            and self.nequi_holder_name.strip()
            and (self.cash_instructions.strip() or self.general_instructions.strip())
        )


class Subscription(BaseModel):
    """Current subscription state for a user. One row per user."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        ACTIVE = "active", "Activa"
        EXPIRED = "expired", "Vencida"
        SUSPENDED = "suspended", "Suspendida"
        CANCELED = "canceled", "Cancelada"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="subscription",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    status = models.CharField(
        max_length=15,
        choices=Status.choices,
        default=Status.PENDING,
    )
    coverage_start = models.DateField(null=True, blank=True)
    coverage_end = models.DateField(null=True, blank=True)
    billing_anchor_day = models.SmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="suspended_subscriptions",
    )
    suspension_reason = models.CharField(max_length=500, default="", blank=True)
    suspension_message = models.CharField(max_length=500, default="", blank=True)
    reactivated_at = models.DateTimeField(null=True, blank=True)
    canceled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=500, default="", blank=True)

    class Meta:
        db_table = "subscriptions_subscription"
        verbose_name = "suscripción"
        verbose_name_plural = "suscripciones"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["pending", "active", "expired", "suspended", "canceled"]),
                name="subscriptions_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(billing_anchor_day__isnull=True)
                | (Q(billing_anchor_day__gte=1) & Q(billing_anchor_day__lte=31)),
                name="subscriptions_anchor_range",
            ),
            models.CheckConstraint(
                condition=Q(coverage_start__isnull=True)
                | Q(coverage_end__isnull=True)
                | Q(coverage_end__gte=F("coverage_start")),
                name="subscriptions_coverage_order",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="pending", coverage_start__isnull=True, coverage_end__isnull=True, canceled_at__isnull=True)
                    | Q(
                        status="active",
                        coverage_start__isnull=False,
                        coverage_end__isnull=False,
                        coverage_end__gte=F("coverage_start"),
                        suspended_at__isnull=True,
                        canceled_at__isnull=True,
                    )
                    | Q(
                        status="expired",
                        coverage_start__isnull=False,
                        coverage_end__isnull=False,
                        coverage_end__gte=F("coverage_start"),
                        suspended_at__isnull=True,
                        canceled_at__isnull=True,
                    )
                    | Q(
                        status="suspended",
                        canceled_at__isnull=True,
                        suspended_at__isnull=False,
                        suspended_by__isnull=False,
                        suspension_message__regex=r".{5,}",
                    )
                    | Q(
                        status="canceled",
                        suspended_at__isnull=True,
                        suspended_by__isnull=True,
                    )
                ),
                name="subscriptions_status_coherence",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "coverage_end"], name="subs_status_cov_end_idx"),
            models.Index(fields=["coverage_end"], name="subs_coverage_end_idx"),
            models.Index(fields=["suspended_at"], name="subs_suspended_at_idx"),
        ]

    def __str__(self) -> str:
        return f"Suscripción {self.user_id} ({self.status})"


class SubscriptionPayment(BaseModel):
    """Manual payment reported by user or registered by admin."""

    class Method(models.TextChoices):
        NEQUI = "nequi", "Nequi"
        CASH = "cash", "Efectivo"

    class Status(models.TextChoices):
        PENDING = "pending", "Pendiente"
        APPROVED = "approved", "Aprobado"
        REJECTED = "rejected", "Rechazado"
        VOIDED = "voided", "Anulado"

    class Source(models.TextChoices):
        USER_REPORT = "user_report", "Reporte de usuario"
        ADMIN_MANUAL = "admin_manual", "Registro administrativo"

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="subscription_payments",
    )
    plan = models.ForeignKey(
        SubscriptionPlan,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    expected_amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=SubscriptionPlan.Currency.choices, default=SubscriptionPlan.Currency.COP)
    method = models.CharField(max_length=10, choices=Method.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    source = models.CharField(max_length=15, choices=Source.choices)
    bootstrap_key = models.CharField(max_length=64, null=True, blank=True, default=None)
    reference = models.CharField(max_length=100, default="", blank=True)
    note = models.CharField(max_length=500, default="", blank=True)
    reported_paid_at = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_subscription_payments",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approved_subscription_payments",
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="rejected_subscription_payments",
    )
    rejection_reason = models.CharField(max_length=500, null=True, blank=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="voided_subscription_payments",
    )
    void_reason = models.CharField(max_length=500, null=True, blank=True)
    review_note = models.CharField(max_length=500, default="", blank=True)
    amount_override_reason = models.CharField(max_length=255, default="", blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    anchor_day_after = models.SmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(31)],
    )

    class Meta:
        db_table = "subscriptions_subscriptionpayment"
        verbose_name = "pago de suscripci?n"
        verbose_name_plural = "pagos de suscripci?n"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="subscriptions_payment_amount_positive"),
            models.CheckConstraint(condition=Q(expected_amount__gt=0), name="subscriptions_payment_expected_positive"),
            models.CheckConstraint(condition=Q(currency="COP"), name="subscriptions_payment_currency_cop"),
            models.CheckConstraint(condition=Q(method__in=["nequi", "cash"]), name="subscriptions_payment_method_valid"),
            models.CheckConstraint(condition=Q(status__in=["pending", "approved", "rejected", "voided"]), name="subscriptions_payment_status_valid"),
            models.CheckConstraint(condition=Q(source__in=["user_report", "admin_manual"]), name="subscriptions_payment_source_valid"),
            models.CheckConstraint(
                condition=Q(bootstrap_key__isnull=True) | Q(source="admin_manual"),
                name="subscriptions_payment_bootstrap_shape",
            ),
            models.CheckConstraint(
                condition=Q(bootstrap_key__isnull=True) | Q(status__in=["approved", "voided"]),
                name="subscriptions_payment_bootstrap_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="pending",
                        approved_at__isnull=True,
                        approved_by__isnull=True,
                        rejected_at__isnull=True,
                        rejected_by__isnull=True,
                        voided_at__isnull=True,
                        voided_by__isnull=True,
                        period_start__isnull=True,
                        period_end__isnull=True,
                    )
                    | Q(
                        status="approved",
                        approved_at__isnull=False,
                        approved_by__isnull=False,
                        rejected_at__isnull=True,
                        rejected_by__isnull=True,
                        voided_at__isnull=True,
                        voided_by__isnull=True,
                        period_start__isnull=False,
                        period_end__isnull=False,
                        period_end__gte=F("period_start"),
                        anchor_day_after__gte=1,
                        anchor_day_after__lte=31,
                    )
                    | Q(
                        status="rejected",
                        rejected_at__isnull=False,
                        rejected_by__isnull=False,
                        rejection_reason__isnull=False,
                        approved_at__isnull=True,
                        approved_by__isnull=True,
                        voided_at__isnull=True,
                        voided_by__isnull=True,
                        period_start__isnull=True,
                        period_end__isnull=True,
                    )
                    | Q(
                        status="voided",
                        voided_at__isnull=False,
                        voided_by__isnull=False,
                        void_reason__isnull=False,
                        approved_at__isnull=False,
                        approved_by__isnull=False,
                        rejected_at__isnull=True,
                        rejected_by__isnull=True,
                        period_start__isnull=False,
                        period_end__isnull=False,
                        period_end__gte=F("period_start"),
                    )
                ),
                name="subscriptions_payment_status_coherence",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["pending", "approved", "voided"]) | (Q(rejection_reason__isnull=False) & Q(rejection_reason__regex=r"[\s\S]{5,}")),
                name="subscriptions_payment_rejection_reason",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["pending", "approved", "rejected"]) | (Q(void_reason__isnull=False) & Q(void_reason__regex=r"[\s\S]{5,}")),
                name="subscriptions_payment_void_reason",
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(status="pending"),
                name="subscriptions_one_pending_payment_per_user",
            ),
            models.UniqueConstraint(
                fields=["method", "reference"],
                condition=Q(method="nequi", status__in=["pending", "approved"]) & ~Q(reference=""),
                name="subscriptions_nequi_reference_uniq",
            ),
            models.UniqueConstraint(
                fields=["user", "method", "reference"],
                condition=Q(method="cash", status__in=["pending", "approved"]) & ~Q(reference=""),
                name="subscriptions_cash_reference_user_uniq",
            ),
            models.UniqueConstraint(
                fields=["bootstrap_key"],
                condition=Q(bootstrap_key__isnull=False) & ~Q(bootstrap_key=""),
                name="subscriptions_bootstrap_key_uniq",
            ),
            models.UniqueConstraint(
                fields=["subscription", "period_start"],
                condition=Q(status="approved"),
                name="subscriptions_payment_period_start_uniq",
            ),
            models.UniqueConstraint(
                fields=["subscription", "period_end"],
                condition=Q(status="approved"),
                name="subscriptions_payment_period_end_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "status"], name="subs_pay_user_status_idx"),
            models.Index(fields=["subscription", "created_at"], name="subs_pay_sub_created_idx"),
            models.Index(fields=["status", "created_at"], name="subs_pay_status_created_idx"),
            models.Index(fields=["approved_at"], name="subs_pay_approved_at_idx"),
            models.Index(fields=["method", "reference"], name="subs_pay_method_ref_idx"),
            models.Index(fields=["period_end"], name="subs_pay_period_end_idx"),
        ]

    def __str__(self) -> str:
        return f"Pago {self.amount} {self.currency} ({self.status})"


class SubscriptionExtension(BaseModel):
    """Manual coverage adjustment (positive or negative)."""

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="extensions",
    )
    days_delta = models.SmallIntegerField()
    previous_start = models.DateField()
    previous_end = models.DateField()
    new_start = models.DateField()
    new_end = models.DateField()
    previous_anchor_day = models.SmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    new_anchor_day = models.SmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    reason = models.CharField(max_length=500)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_subscription_extensions",
    )

    class Meta:
        db_table = "subscriptions_subscriptionextension"
        verbose_name = "extensi?n de suscripci?n"
        verbose_name_plural = "extensiones de suscripci?n"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(days_delta__gte=-365) & Q(days_delta__lte=365) & ~Q(days_delta=0),
                name="subscriptions_ext_days_delta_range",
            ),
            models.CheckConstraint(
                condition=Q(previous_anchor_day__gte=1) & Q(previous_anchor_day__lte=31),
                name="subscriptions_ext_prev_anchor_range",
            ),
            models.CheckConstraint(
                condition=Q(new_anchor_day__gte=1) & Q(new_anchor_day__lte=31),
                name="subscriptions_ext_new_anchor_range",
            ),
            models.CheckConstraint(
                condition=Q(new_start__lte=F("new_end")),
                name="subscriptions_ext_new_order",
            ),
            models.CheckConstraint(
                condition=Q(previous_start__lte=F("previous_end")),
                name="subscriptions_ext_prev_order",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(days_delta__gt=0) & Q(new_end__gt=F("previous_end")))
                    | (Q(days_delta__lt=0) & Q(new_end__lt=F("previous_end")))
                ),
                name="subscriptions_ext_delta_effect",
            ),
            models.CheckConstraint(
                condition=Q(reason__regex=r"[\s\S]{5,}"),
                name="subscriptions_ext_reason_min_length",
            ),
        ]
        indexes = [
            models.Index(fields=["subscription", "created_at"], name="subs_ext_sub_created_idx"),
        ]

    def __str__(self) -> str:
        return f"Extensi?n {self.days_delta} d?as ({self.subscription_id})"


class SubscriptionEvent(BaseModel):
    """Immutable functional timeline for a subscription."""

    class ActorType(models.TextChoices):
        SYSTEM = "system", "Sistema"
        ADMIN = "admin", "Administrador"
        USER = "user", "Usuario"

    class EventType(models.TextChoices):
        SUBSCRIPTION_CREATED = "subscription_created", "Suscripci?n creada"
        PAYMENT_REPORTED = "payment_reported", "Pago reportado"
        PAYMENT_APPROVED = "payment_approved", "Pago aprobado"
        PAYMENT_REJECTED = "payment_rejected", "Pago rechazado"
        PAYMENT_VOIDED = "payment_voided", "Pago anulado"
        SUBSCRIPTION_ACTIVATED = "subscription_activated", "Suscripci?n activada"
        SUBSCRIPTION_RENEWED = "subscription_renewed", "Suscripci?n renovada"
        SUBSCRIPTION_EXPIRED = "subscription_expired", "Suscripci?n vencida"
        SUBSCRIPTION_SUSPENDED = "subscription_suspended", "Suscripci?n suspendida"
        SUBSCRIPTION_REACTIVATED = "subscription_reactivated", "Suscripci?n reactivada"
        SUBSCRIPTION_EXTENDED = "subscription_extended", "Suscripci?n extendida"
        SUBSCRIPTION_CANCELED = "subscription_canceled", "Suscripci?n cancelada"
        SUBSCRIPTION_MIGRATED = "subscription_migrated", "Suscripci?n migrada"
        SUSPENSION_MESSAGE_UPDATED = "suspension_message_updated", "Mensaje de suspensi?n actualizado"

    subscription = models.ForeignKey(
        Subscription,
        on_delete=models.PROTECT,
        related_name="events",
    )
    payment = models.ForeignKey(
        SubscriptionPayment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="events",
    )
    extension = models.ForeignKey(
        SubscriptionExtension,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="events",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="subscription_events",
    )
    actor_type = models.CharField(max_length=10, choices=ActorType.choices, default=ActorType.SYSTEM)
    event_type = models.CharField(max_length=40, choices=EventType.choices)
    message = models.CharField(max_length=500)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "subscriptions_subscriptionevent"
        verbose_name = "evento de suscripci?n"
        verbose_name_plural = "eventos de suscripci?n"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(actor_type__in=["system", "admin", "user"]),
                name="subscriptions_event_actor_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(event_type__in=[
                    "subscription_created",
                    "payment_reported",
                    "payment_approved",
                    "payment_rejected",
                    "payment_voided",
                    "subscription_activated",
                    "subscription_renewed",
                    "subscription_expired",
                    "subscription_suspended",
                    "subscription_reactivated",
                    "subscription_extended",
                    "subscription_canceled",
                    "subscription_migrated",
                    "suspension_message_updated",
                ]),
                name="subscriptions_event_type_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["subscription", "created_at"], name="subs_evt_sub_created_idx"),
            models.Index(fields=["event_type", "created_at"], name="subs_evt_type_created_idx"),
            models.Index(fields=["payment"], name="subs_evt_payment_idx"),
            models.Index(fields=["extension"], name="subs_evt_extension_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} ({self.subscription_id})"
