"""Domain exceptions for subscriptions."""

from rest_framework import exceptions, status


class SubscriptionError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "La operación de suscripción no es válida."
    default_code = "subscription_error"


class SubscriptionNotFound(SubscriptionError):
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "La suscripción no existe."
    default_code = "subscription_not_found"


class InvalidSubscriptionTransition(SubscriptionError):
    default_detail = "La transición de suscripción no es válida."
    default_code = "invalid_subscription_transition"


class SubscriptionCanceledError(SubscriptionError):
    default_detail = "La suscripción está cancelada."
    default_code = "subscription_canceled"


class SubscriptionAlreadySuspended(SubscriptionError):
    default_detail = "La suscripción ya está suspendida."
    default_code = "subscription_already_suspended"


class SubscriptionNotSuspended(SubscriptionError):
    default_detail = "La suscripción no está suspendida."
    default_code = "subscription_not_suspended"


class PaymentError(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "La operación de pago no es válida."
    default_code = "payment_error"


class InvalidPaymentTransition(PaymentError):
    default_detail = "La transición del pago no es válida."
    default_code = "invalid_payment_transition"


class PaymentNotPending(PaymentError):
    default_detail = "El pago no está pendiente."
    default_code = "payment_not_pending"


class PendingPaymentExists(PaymentError):
    default_detail = "Ya existe un pago pendiente."
    default_code = "pending_payment_exists"


class DuplicatePaymentReference(PaymentError):
    default_detail = "La referencia de pago ya fue utilizada."
    default_code = "duplicate_payment_reference"


class PaymentNotApprovable(PaymentError):
    default_detail = "El pago no puede aprobarse."
    default_code = "payment_not_approvable"


class PaymentNotLatest(PaymentError):
    default_detail = "Solo se puede anular el último pago aprobado."
    default_code = "payment_not_latest"


class PaymentFollowedByExtension(PaymentError):
    default_detail = "No se puede anular el pago porque existe una extensión posterior."
    default_code = "payment_followed_by_extension"


class FirstPaymentRequired(PaymentError):
    default_detail = "Se requiere al menos un pago aprobado."
    default_code = "first_payment_required"


class InvalidExtension(SubscriptionError):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "La extensión no es válida."
    default_code = "invalid_extension"


class ExtensionWouldEndCoverage(InvalidExtension):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "La extensión dejaría la cobertura en un estado inválido."
    default_code = "extension_would_end_coverage"


class CannotSuspendStaff(SubscriptionError):
    default_detail = "No se puede suspender la suscripción de un usuario staff."
    default_code = "cannot_suspend_staff"
