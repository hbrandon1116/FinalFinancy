from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.idempotency import run_idempotent
from apps.common.models import AdminAuditLog, IdempotencyRecord
from apps.common.money import to_jsonable
from apps.common.permissions import IsActiveAccount

from .models import Subscription, SubscriptionEvent, SubscriptionPayment
from .permissions import IsAdminRole
from .serializers import (
    AdminApprovePaymentSerializer,
    AdminAuditSerializer,
    AdminExtensionSerializer,
    AdminReactivateSerializer,
    AdminRegisterPaymentSerializer,
    AdminRejectPaymentSerializer,
    AdminSubscriptionPaymentSerializer,
    AdminSubscriptionSerializer,
    AdminSuspendSerializer,
    AdminVoidPaymentSerializer,
    ReportPaymentSerializer,
    SubscriptionPaymentUserSerializer,
    SubscriptionStatusSerializer,
)
from .services.access import evaluate_access
from .services.extensions import create_extension
from .services.payments import approve_payment, register_payment, reject_payment, void_payment
from .services.subscriptions import get_subscription_for_user, reactivate_subscription, suspend_subscription


def idempotent_response(body, status_code, replayed):
    response = Response(body, status=status_code)
    if replayed:
        response["Idempotent-Replay"] = "true"
    return response


class MySubscriptionStatusView(APIView):
    permission_classes = [IsActiveAccount]

    def get(self, request):
        sub = Subscription.objects.filter(user=request.user).select_related('plan').first()
        decision = evaluate_access(request.user)
        latest = None
        if sub is not None:
            latest = sub.payments.order_by('-created_at').first()
        payload = {
            'has_subscription': sub is not None,
            'status': sub.status if sub else None,
            'access_allowed': decision.allowed,
            'access_state': decision.state,
            'access_reason': decision.reason,
            'coverage_start': decision.coverage_start,
            'coverage_end': decision.coverage_end,
            'days_remaining': decision.days_remaining,
            'message': decision.message,
            'latest_payment': latest,
        }
        return Response(SubscriptionStatusSerializer(payload).data)


class MySubscriptionPaymentsView(APIView):
    permission_classes = [IsActiveAccount]

    def get(self, request):
        sub = Subscription.objects.filter(user=request.user).first()
        if sub is None:
            return Response([])
        qs = sub.payments.order_by('-created_at')
        return Response(SubscriptionPaymentUserSerializer(qs, many=True).data)

    def post(self, request):
        def execute():
            sub = get_subscription_for_user(request.user)
            serializer = ReportPaymentSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            payment = register_payment(
                subscription=sub,
                actor=request.user,
                method=data['method'],
                source=SubscriptionPayment.Source.USER_REPORT,
                reference=data.get('reference', ''),
                note=data.get('note', ''),
                reported_paid_at=data.get('reported_paid_at'),
            )
            return status.HTTP_201_CREATED, to_jsonable(SubscriptionPaymentUserSerializer(payment).data)

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_SUBSCRIPTION_REPORT_PAYMENT,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)


class MySubscriptionEventsView(APIView):
    permission_classes = [IsActiveAccount]

    def get(self, request):
        sub = Subscription.objects.filter(user=request.user).first()
        if sub is None:
            return Response([])
        events = sub.events.order_by('-created_at')[:100]
        data = [
            {
                'id': e.id,
                'event_type': e.event_type,
                'message': e.message,
                'created_at': e.created_at,
            }
            for e in events
        ]
        return Response(data)


# --- Admin ---

class AdminSubscriptionListView(ListAPIView):
    permission_classes = [IsAuthenticated, IsAdminRole]
    serializer_class = AdminSubscriptionSerializer

    def get_queryset(self):
        from django.db.models import Count, Q
        qs = Subscription.objects.select_related('user', 'plan').annotate(
            pending_payments_count=Count('payments', filter=Q(payments__status=SubscriptionPayment.Status.PENDING)),
        ).order_by('-created_at')
        status_param = self.request.query_params.get('status')
        if status_param:
            qs = qs.filter(status=status_param)
        user_id = self.request.query_params.get('user_id')
        if user_id:
            qs = qs.filter(user_id=user_id)
        search = (self.request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(Q(user__email__icontains=search) | Q(user__full_name__icontains=search))
        pending = (self.request.query_params.get('pending_payments') or '').strip().lower()
        if pending in {'1', 'true', 'yes'}:
            qs = qs.filter(pending_payments_count__gt=0)
        return qs


class AdminSubscriptionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, pk):
        from django.db.models import Count, Q
        qs = Subscription.objects.select_related('user', 'plan').annotate(
            pending_payments_count=Count('payments', filter=Q(payments__status=SubscriptionPayment.Status.PENDING)),
        )
        sub = get_object_or_404(qs, pk=pk)
        return Response(AdminSubscriptionSerializer(sub).data)


class AdminSubscriptionPaymentsView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, pk):
        sub = get_object_or_404(Subscription, pk=pk)
        qs = sub.payments.select_related('user').order_by('-created_at')
        return Response(AdminSubscriptionPaymentSerializer(qs, many=True).data)

    def post(self, request, pk):
        def execute():
            sub = get_object_or_404(Subscription, pk=pk)
            serializer = AdminRegisterPaymentSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            payment = register_payment(
                subscription=sub,
                actor=request.user,
                method=data['method'],
                source=SubscriptionPayment.Source.ADMIN_MANUAL,
                reference=data.get('reference', ''),
                note=data.get('note', ''),
                review_note=data.get('review_note', ''),
                reported_paid_at=data.get('reported_paid_at'),
                amount=data.get('amount'),
                amount_override_reason=data.get('amount_override_reason', ''),
                request_id=getattr(request, 'request_id', ''),
            )
            return status.HTTP_201_CREATED, to_jsonable(AdminSubscriptionPaymentSerializer(payment).data)

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_SUBSCRIPTION_ADMIN_PAYMENT,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)


class AdminPaymentApproveView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        serializer = AdminApprovePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = approve_payment(
            payment_id=pk,
            actor=request.user,
            review_note=serializer.validated_data.get('review_note', ''),
            request_id=getattr(request, 'request_id', ''),
        )
        return Response(AdminSubscriptionPaymentSerializer(payment).data)


class AdminPaymentRejectView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        serializer = AdminRejectPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = reject_payment(
            payment_id=pk,
            actor=request.user,
            reason=serializer.validated_data['reason'],
            review_note=serializer.validated_data.get('review_note', ''),
            request_id=getattr(request, 'request_id', ''),
        )
        return Response(AdminSubscriptionPaymentSerializer(payment).data)


class AdminPaymentVoidView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        serializer = AdminVoidPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = void_payment(
            payment_id=pk,
            actor=request.user,
            reason=serializer.validated_data['reason'],
            request_id=getattr(request, 'request_id', ''),
        )
        return Response(AdminSubscriptionPaymentSerializer(payment).data)


class AdminSubscriptionSuspendView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        serializer = AdminSuspendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sub = suspend_subscription(
            subscription_id=pk,
            actor=request.user,
            reason=serializer.validated_data['reason'],
            user_message=serializer.validated_data['user_message'],
            request_id=getattr(request, 'request_id', ''),
        )
        return Response(AdminSubscriptionSerializer(sub).data)


class AdminSubscriptionReactivateView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        serializer = AdminReactivateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        sub = reactivate_subscription(
            subscription_id=pk,
            actor=request.user,
            reason=serializer.validated_data.get('reason', ''),
            request_id=getattr(request, 'request_id', ''),
        )
        return Response(AdminSubscriptionSerializer(sub).data)


class AdminSubscriptionExtendView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def post(self, request, pk):
        def execute():
            serializer = AdminExtensionSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            ext = create_extension(
                subscription_id=pk,
                actor=request.user,
                days=serializer.validated_data['days'],
                reason=serializer.validated_data['reason'],
                request_id=getattr(request, 'request_id', ''),
            )
            return status.HTTP_201_CREATED, to_jsonable({
                'id': ext.id,
                'subscription_id': ext.subscription_id,
                'days': ext.days,
                'previous_coverage_start': ext.previous_coverage_start,
                'previous_coverage_end': ext.previous_coverage_end,
                'new_coverage_start': ext.new_coverage_start,
                'new_coverage_end': ext.new_coverage_end,
                'reason': ext.reason,
                'created_at': ext.created_at,
            })

        status_code, body, replayed = run_idempotent(
            request,
            user=request.user,
            operation=IdempotencyRecord.OPERATION_SUBSCRIPTION_EXTENSION,
            execute=execute,
        )
        return idempotent_response(body, status_code, replayed)


class AdminSubscriptionAuditView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request, pk):
        sub = get_object_or_404(Subscription, pk=pk)
        # audit log is generic (target_type/id) - filter by subscription target
        logs = AdminAuditLog.objects.filter(
            target_type=AdminAuditLog.TargetType.SUBSCRIPTION,
            target_id=str(sub.id),
        ).order_by('-created_at')[:100]
        return Response(AdminAuditSerializer(logs, many=True).data)

class AdminAccessView(APIView):
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        return Response({'can_manage_subscriptions': True})
