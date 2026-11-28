"""User API serializers.

Phase 1 implements login, profile and account-management serializers. The
registration serializer only validates data: the public registration endpoint is
intentionally not enabled until phase 2 can create the default Category catalog
in the same transaction.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .exceptions import DuplicateResource, ReauthenticationFailed
from .services import authenticate_user

User = get_user_model()


class UserResourceSerializer(serializers.ModelSerializer):
    """The exact public UserResource defined by the API contract."""

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "is_active",
            "terms_accepted_at",
            "date_joined",
            "updated_at",
        )
        read_only_fields = fields


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """Profile fields the authenticated user is allowed to change.

    The contract only permits ``full_name``. Unknown fields are rejected instead
    of being silently ignored so a client cannot believe that it changed an
    email, password or authorization flag through this endpoint.
    """

    allowed_fields = frozenset({"full_name"})

    class Meta:
        model = User
        fields = ("full_name",)
        extra_kwargs = {
            "full_name": {
                "required": True,
                "allow_blank": False,
                "max_length": 150,
            }
        }

    def validate(self, attrs):
        data = self.initial_data
        if not hasattr(data, "keys"):
            raise serializers.ValidationError(
                {"non_field_errors": ["El cuerpo debe ser un objeto JSON."]}
            )

        if not data:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Debe enviar al menos un campo modificable."
                    ]
                }
            )

        forbidden = sorted(set(data.keys()) - self.allowed_fields)
        if forbidden:
            raise serializers.ValidationError(
                {
                    field: ["Este campo no se puede modificar."]
                    for field in forbidden
                }
            )

        return attrs

    def validate_full_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "El nombre completo debe tener al menos 2 caracteres."
            )
        return value


class LoginSerializer(serializers.Serializer):
    """Authenticate with email and password without revealing account state."""

    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128,
    )

    def validate_email(self, value):
        return User.objects.normalize_email(value)

    def validate(self, attrs):
        # The service returns one generic error for unknown, inactive, deleted
        # and wrong-password accounts to prevent account enumeration.
        attrs["user"] = authenticate_user(
            attrs["email"],
            attrs["password"],
            request=self.context.get("request"),
        )
        return attrs


class PasswordChangeSerializer(serializers.Serializer):
    """Change the password of the authenticated user."""

    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128,
    )
    new_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128,
        min_length=8,
    )

    def validate_current_password(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.check_password(value):
            raise ReauthenticationFailed()
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if attrs["current_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {
                    "new_password": [
                        "La nueva contraseña debe ser diferente de la actual."
                    ]
                }
            )

        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {"new_password": list(exc.messages)}
            ) from exc

        return attrs


class ReauthenticationSerializer(serializers.Serializer):
    """Re-authenticate before a sensitive account operation."""

    current_password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128,
    )

    def validate_current_password(self, value):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if user is None or not user.check_password(value):
            raise ReauthenticationFailed()
        return value


class DeleteAccountSerializer(ReauthenticationSerializer):
    """Confirm identity and deletion intent before anonymizing the account."""

    confirm = serializers.BooleanField()

    def validate_confirm(self, value):
        if value is not True:
            raise serializers.ValidationError(
                "Debe confirmar explícitamente la eliminación de la cuenta."
            )
        return value


class RegistrationSerializer(serializers.Serializer):
    """Validation-only registration contract for phase 2.

    The endpoint is not registered in phase 1 because creating a user without
    default categories would violate the canonical registration transaction.
    Once Category exists, the phase 2 service will use this serializer and set
    ``terms_accepted_at`` on the server before creating the catalog atomically.
    """

    full_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=128,
        min_length=8,
    )
    accept_terms = serializers.BooleanField()

    def validate_full_name(self, value):
        value = value.strip()
        if len(value) < 2:
            raise serializers.ValidationError(
                "El nombre completo debe tener al menos 2 caracteres."
            )
        return value

    def validate_email(self, value):
        value = User.objects.normalize_email(value)
        if User.objects.filter(email__iexact=value).exists():
            raise DuplicateResource(
                "Ya existe una cuenta con ese correo electrónico."
            )
        return value

    def validate_accept_terms(self, value):
        if value is not True:
            raise serializers.ValidationError(
                "Debe aceptar los términos y condiciones."
            )
        return value

    def validate(self, attrs):
        candidate = User(
            email=attrs.get("email", ""),
            full_name=attrs.get("full_name", ""),
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {"password": list(exc.messages)}
            ) from exc
        return attrs
