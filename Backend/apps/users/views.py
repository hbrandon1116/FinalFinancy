"""Authentication, profile and account-management API views."""

from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.generics import RetrieveUpdateAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import (
    DeleteAccountSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    ReauthenticationSerializer,
    RegistrationSerializer,
    UserResourceSerializer,
)
from .services import (
    anonymize_account,
    change_password,
    create_token_pair,
    deactivate_account,
    register_user,
    revoke_refresh_token,
    rotate_refresh_token,
)
from .throttles import (
    CsrfRateThrottle,
    LoginAccountRateThrottle,
    LoginIPRateThrottle,
    LogoutRateThrottle,
    RefreshRateThrottle,
    RegisterRateThrottle,
)
from .tokens import (
    access_token_expires_in,
    clear_refresh_cookie,
    enforce_csrf,
    renew_csrf_cookie,
    set_csrf_cookie,
    set_refresh_cookie,
)


def _token_response_payload(user, access) -> dict:
    return {
        "user": UserResourceSerializer(user).data,
        "access": str(access),
        "token_type": "Bearer",
        "expires_in": access_token_expires_in(),
    }


class PublicAuthAPIView(APIView):
    """Public auth view that keeps AuthenticationFailed as HTTP 401.

    DRF converts AuthenticationFailed to 403 when the view has no authenticator
    from which to obtain a WWW-Authenticate header. These views are public, but
    invalid credentials/tokens are still authentication failures, so provide the
    contract's Bearer challenge without installing an authenticator.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        return "Bearer"


class RegisterView(PublicAuthAPIView):
    """POST /api/v1/auth/register/ — account + default categories."""

    throttle_classes = [RegisterRateThrottle]

    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = register_user(
            full_name=data["full_name"],
            email=data["email"],
            password=data["password"],
        )

        refresh, access = create_token_pair(user)
        response = Response(
            _token_response_payload(user, access),
            status=status.HTTP_201_CREATED,
        )
        set_refresh_cookie(response, refresh)
        set_csrf_cookie(request, response)
        return response


class LoginView(PublicAuthAPIView):
    """POST /api/v1/auth/login/ — email/password authentication."""

    throttle_classes = [LoginIPRateThrottle, LoginAccountRateThrottle]

    def post(self, request):
        serializer = LoginSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]

        refresh, access = create_token_pair(user)
        response = Response(
            _token_response_payload(user, access),
            status=status.HTTP_200_OK,
        )
        set_refresh_cookie(response, refresh)
        set_csrf_cookie(request, response)
        return response


class RefreshView(PublicAuthAPIView):
    """POST /api/v1/auth/refresh/ — cookie + explicit CSRF rotation."""

    throttle_classes = [RefreshRateThrottle]

    def post(self, request):
        enforce_csrf(request)
        raw_refresh = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        _user, access, refresh = rotate_refresh_token(raw_refresh)

        response = Response(
            {
                "access": str(access),
                "token_type": "Bearer",
                "expires_in": access_token_expires_in(),
            },
            status=status.HTTP_200_OK,
        )
        set_refresh_cookie(response, refresh)
        set_csrf_cookie(request, response)
        return response

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        # The contract requires deleting an invalid refresh cookie. CSRF
        # failures are intentionally excluded: the token may still be valid and
        # the client only needs to fetch/use a new CSRF cookie.
        if isinstance(exc, AuthenticationFailed):
            clear_refresh_cookie(response)
        return response


class LogoutView(PublicAuthAPIView):
    """POST /api/v1/auth/logout/ — revoke the cookie token."""

    throttle_classes = [LogoutRateThrottle]

    def post(self, request):
        enforce_csrf(request)
        raw_refresh = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        revoke_refresh_token(raw_refresh)

        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if isinstance(exc, AuthenticationFailed):
            clear_refresh_cookie(response)
        return response


class CsrfView(PublicAuthAPIView):
    """GET /api/v1/auth/csrf/ — create or rotate the readable CSRF cookie."""

    throttle_classes = [CsrfRateThrottle]

    def get(self, request):
        response = Response(status=status.HTTP_204_NO_CONTENT)
        renew_csrf_cookie(request, response)
        return response


class MeView(RetrieveUpdateAPIView):
    """GET/PATCH/DELETE /api/v1/users/me/."""

    permission_classes = [IsAuthenticated]
    serializer_class = UserResourceSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_object(self):
        return self.request.user

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = ProfileUpdateSerializer(
            instance=instance,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(
            UserResourceSerializer(instance).data,
            status=status.HTTP_200_OK,
        )

    def delete(self, request, *args, **kwargs):
        serializer = DeleteAccountSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        anonymize_account(request.user)

        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response


class PasswordChangeView(APIView):
    """POST /api/v1/users/me/password/."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "options"]

    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        change_password(request.user, serializer.validated_data["new_password"])

        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response


class DeactivateAccountView(APIView):
    """POST /api/v1/users/me/deactivate/."""

    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "options"]

    def post(self, request):
        serializer = ReauthenticationSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        deactivate_account(request.user)

        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response
