"""Authentication, profile and account-management routes."""

from django.urls import path

from .views import (
    CsrfView,
    DeactivateAccountView,
    LoginView,
    LogoutView,
    MeView,
    PasswordChangeView,
    RefreshView,
    RegisterView,
)

app_name = "users"

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", RefreshView.as_view(), name="auth-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/csrf/", CsrfView.as_view(), name="auth-csrf"),
    path("users/me/", MeView.as_view(), name="user-me"),
    path(
        "users/me/password/",
        PasswordChangeView.as_view(),
        name="user-password",
    ),
    path(
        "users/me/deactivate/",
        DeactivateAccountView.as_view(),
        name="user-deactivate",
    ),
]
