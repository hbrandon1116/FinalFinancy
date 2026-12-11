from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from .models import Subscription, SubscriptionEvent, SubscriptionPayment


class SubscriptionPlanSerializer(serializers.Serializer):
    code = serializers.CharField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    currency = serializers.CharField()


class SubscriptionPaymentUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPayment
        fields = [
            'id', 'status', 'method', 'source', 'amount', 'currency',
            'reference', 'reported_paid_at', 'period_start', 'period_end',
            'created_at', 'approved_at', 'rejected_at',
        ]
        read_only_fields = fields


class SubscriptionStatusSerializer(serializers.Serializer):
    has_subscription = serializers.BooleanField()
    status = serializers.CharField(allow_null=True)
    access_allowed = serializers.BooleanField()
    access_state = serializers.CharField()
    access_reason = serializers.CharField(allow_null=True)
    coverage_start = serializers.DateField(allow_null=True)
    coverage_end = serializers.DateField(allow_null=True)
    days_remaining = serializers.IntegerField()
    message = serializers.CharField(allow_null=True)
    latest_payment = SubscriptionPaymentUserSerializer(allow_null=True)


class ReportPaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=SubscriptionPayment.Method.choices)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default='')
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    reported_paid_at = serializers.DateField(required=False, allow_null=True)

    def validate_reported_paid_at(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError('La fecha reportada no puede ser futura.')
        return value


class AdminSubscriptionPaymentSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source='user.email', read_only=True)

    class Meta:
        model = SubscriptionPayment
        fields = [
            'id', 'user_id', 'user_email', 'subscription_id', 'plan_id', 'status', 'method', 'source',
            'amount', 'expected_amount', 'currency', 'reference', 'note',
            'reported_paid_at', 'period_start', 'period_end', 'anchor_day_after',
            'review_note', 'rejection_reason', 'amount_override_reason',
            'created_by_id', 'approved_by_id', 'rejected_by_id', 'voided_by_id',
            'created_at', 'approved_at', 'rejected_at', 'voided_at',
        ]
        read_only_fields = fields


class AdminSubscriptionSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source='user.email', read_only=True)
    user_full_name = serializers.CharField(source='user.full_name', read_only=True)
    plan_amount = serializers.DecimalField(source='plan.amount', max_digits=14, decimal_places=2, read_only=True)
    plan_currency = serializers.CharField(source='plan.currency', read_only=True)
    pending_payments_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Subscription
        fields = [
            'id', 'user_id', 'user_email', 'user_full_name', 'plan_id', 'plan_amount', 'plan_currency',
            'pending_payments_count',
            'status', 'billing_anchor_day', 'coverage_start', 'coverage_end',
            'suspended_at', 'suspension_message', 'canceled_at', 'created_at', 'updated_at',
        ]
        read_only_fields = fields


class AdminRegisterPaymentSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=SubscriptionPayment.Method.choices)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default='')
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    review_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    reported_paid_at = serializers.DateField(required=False, allow_null=True)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    amount_override_reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')


class AdminApprovePaymentSerializer(serializers.Serializer):
    review_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')


class AdminRejectPaymentSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)
    review_note = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')


class AdminVoidPaymentSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


class AdminSuspendSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)
    user_message = serializers.CharField(max_length=500)


class AdminReactivateSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')


class AdminExtensionSerializer(serializers.Serializer):
    days = serializers.IntegerField()
    reason = serializers.CharField(max_length=500)


class AdminAuditSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    actor_id = serializers.UUIDField(allow_null=True)
    action = serializers.CharField()
    target_type = serializers.CharField()
    target_id = serializers.CharField()
    reason = serializers.CharField()
    before = serializers.JSONField(allow_null=True)
    after = serializers.JSONField(allow_null=True)
    created_at = serializers.DateTimeField()
