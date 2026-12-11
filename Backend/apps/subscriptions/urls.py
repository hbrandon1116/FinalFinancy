from django.urls import path

from .views import (
    AdminAccessView,
    AdminPaymentApproveView,
    AdminPaymentRejectView,
    AdminPaymentVoidView,
    AdminSubscriptionAuditView,
    AdminSubscriptionDetailView,
    AdminSubscriptionExtendView,
    AdminSubscriptionListView,
    AdminSubscriptionPaymentsView,
    AdminSubscriptionReactivateView,
    AdminSubscriptionSuspendView,
    MySubscriptionEventsView,
    MySubscriptionPaymentsView,
    MySubscriptionStatusView,
)

urlpatterns = [
    path('subscriptions/admin/access/', AdminAccessView.as_view(), name='subscription-admin-access'),
    path('subscriptions/me/', MySubscriptionStatusView.as_view(), name='subscription-me'),
    path('subscriptions/me/payments/', MySubscriptionPaymentsView.as_view(), name='subscription-me-payments'),
    path('subscriptions/me/events/', MySubscriptionEventsView.as_view(), name='subscription-me-events'),

    path('admin/subscriptions/', AdminSubscriptionListView.as_view(), name='admin-subscription-list'),
    path('admin/subscriptions/<uuid:pk>/', AdminSubscriptionDetailView.as_view(), name='admin-subscription-detail'),
    path('admin/subscriptions/<uuid:pk>/payments/', AdminSubscriptionPaymentsView.as_view(), name='admin-subscription-payments'),
    path('admin/subscriptions/<uuid:pk>/suspend/', AdminSubscriptionSuspendView.as_view(), name='admin-subscription-suspend'),
    path('admin/subscriptions/<uuid:pk>/reactivate/', AdminSubscriptionReactivateView.as_view(), name='admin-subscription-reactivate'),
    path('admin/subscriptions/<uuid:pk>/extensions/', AdminSubscriptionExtendView.as_view(), name='admin-subscription-extend'),
    path('admin/subscriptions/<uuid:pk>/audit/', AdminSubscriptionAuditView.as_view(), name='admin-subscription-audit'),
    path('admin/subscription-payments/<uuid:pk>/approve/', AdminPaymentApproveView.as_view(), name='admin-subscription-payment-approve'),
    path('admin/subscription-payments/<uuid:pk>/reject/', AdminPaymentRejectView.as_view(), name='admin-subscription-payment-reject'),
    path('admin/subscription-payments/<uuid:pk>/void/', AdminPaymentVoidView.as_view(), name='admin-subscription-payment-void'),
]
