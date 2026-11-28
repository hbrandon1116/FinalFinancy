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
)

app_name = "users"

urlpatterns = [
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
# POST /auth/register/ is intentionally absent until phase 2 can create the
# default Category catalog in the same transaction as the User.
