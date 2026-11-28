"""HTTP-level tests for the phase 1 authentication gate.

These tests exercise the real Django URLconf, DRF views, cookies, JWT rotation,
blacklist and explicit CSRF validation. They require a test database; in CI they
are intended to run against PostgreSQL, as required by the project settings.
"""

from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken, TokenError

from apps.users.models import User

LOGIN_URL = "/api/v1/auth/login/"
REFRESH_URL = "/api/v1/auth/refresh/"
LOGOUT_URL = "/api/v1/auth/logout/"
CSRF_URL = "/api/v1/auth/csrf/"
ME_URL = "/api/v1/users/me/"
PASSWORD_URL = "/api/v1/users/me/password/"
DEACTIVATE_URL = "/api/v1/users/me/deactivate/"


class AuthenticationAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        # PostgreSQL is the required test database. The fallback SQLite test
        # environment cannot evaluate the POSIX character class in the
        # users_user_full_name_valid check constraint, so endpoint tests use
        # SQLite's test-only PRAGMA to exercise the HTTP/JWT/CSRF behavior.
        # PostgreSQL constraint validation remains a separate acceptance item.
        if connection.vendor == "sqlite":
            with connection.cursor() as cursor:
                cursor.execute("PRAGMA ignore_check_constraints = ON")

        cls.password = "ClaveSegura123"
        cls.new_password = "NuevaClaveSegura456"
        accepted_at = timezone.now()
        cls.user = User.objects.create_user(
            email="laura@example.com",
            password=cls.password,
            full_name="Laura Gómez",
            terms_accepted_at=accepted_at,
        )
        cls.other_user = User.objects.create_user(
            email="carlos@example.com",
            password=cls.password,
            full_name="Carlos Pérez",
            terms_accepted_at=accepted_at,
        )
        cls.inactive_user = User.objects.create_user(
            email="inactivo@example.com",
            password=cls.password,
            full_name="Usuario Inactivo",
            terms_accepted_at=accepted_at,
            is_active=False,
        )
        cls.anonymized_user = User.objects.create_user(
            email="anonimo@example.com",
            password=cls.password,
            full_name="Usuario Anónimo",
            terms_accepted_at=accepted_at,
            is_active=False,
        )
        cls.anonymized_user.deactivated_at = timezone.now()
        cls.anonymized_user.anonymized_at = timezone.now()
        cls.anonymized_user.save(
            update_fields=[
                "deactivated_at",
                "anonymized_at",
            ]
        )

    def setUp(self):
        cache.clear()
        self.client = APIClient(enforce_csrf_checks=True)
        for user in (
            self.user,
            self.other_user,
            self.inactive_user,
            self.anonymized_user,
        ):
            user.refresh_from_db()

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------

    def test_login_success_returns_user_and_access_without_refresh_json(self):
        response = self._login()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            set(response.data),
            {"user", "access", "token_type", "expires_in"},
        )
        self.assertNotIn("refresh", response.data)
        self.assertEqual(response.data["token_type"], "Bearer")
        self.assertEqual(
            response.data["expires_in"],
            int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()),
        )

        user_data = response.data["user"]
        self.assertEqual(user_data["id"], str(self.user.id))
        self.assertEqual(user_data["email"], self.user.email)
        self.assertEqual(user_data["full_name"], self.user.full_name)
        self.assertNotIn("password", user_data)
        self.assertNotIn("is_staff", user_data)
        self.assertNotIn("is_superuser", user_data)

        token = AccessToken(response.data["access"])
        self.assertEqual(token[api_settings.USER_ID_CLAIM], str(self.user.id))

        refresh_cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        self.assertTrue(bool(refresh_cookie["httponly"]))
        self.assertEqual(
            refresh_cookie["path"],
            settings.REFRESH_COOKIE_PATH,
        )
        self.assertEqual(
            int(refresh_cookie["max-age"]),
            settings.REFRESH_COOKIE_MAX_AGE,
        )
        self.assertEqual(
            refresh_cookie["samesite"],
            settings.REFRESH_COOKIE_SAMESITE,
        )

        csrf_cookie = response.cookies[settings.CSRF_COOKIE_NAME]
        self.assertFalse(bool(csrf_cookie["httponly"]))
        self.assertEqual(csrf_cookie["path"], "/")

    def test_login_normalizes_email_case_and_whitespace(self):
        response = self.client.post(
            LOGIN_URL,
            {
                "email": "  LAURA@EXAMPLE.COM  ",
                "password": self.password,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["user"]["email"], self.user.email)

    def test_login_rejects_unknown_email_and_wrong_password_generically(self):
        unknown = self.client.post(
            LOGIN_URL,
            {"email": "nadie@example.com", "password": self.password},
            format="json",
        )
        wrong = self.client.post(
            LOGIN_URL,
            {"email": self.user.email, "password": "ClaveIncorrecta999"},
            format="json",
        )

        for response in (unknown, wrong):
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
            self.assertEqual(response.data["error"]["code"], "invalid_credentials")
            self.assertEqual(
                response.data["error"]["message"],
                "Correo o contraseña incorrectos.",
            )
        self.assertEqual(
            unknown.data["error"]["message"],
            wrong.data["error"]["message"],
        )

    def test_inactive_and_anonymized_users_cannot_login(self):
        for email in (self.inactive_user.email, self.anonymized_user.email):
            response = self.client.post(
                LOGIN_URL,
                {"email": email, "password": self.password},
                format="json",
            )
            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
                email,
            )
            self.assertEqual(
                response.data["error"]["code"],
                "invalid_credentials",
            )

    def test_login_ip_throttling_returns_429(self):
        # Distinct normalized emails keep the per-account limiter inactive while
        # the per-IP limiter rejects the eleventh attempt.
        for index in range(10):
            response = self.client.post(
                LOGIN_URL,
                {
                    "email": f"ip-throttle-{index}@example.com",
                    "password": "ClaveIncorrecta999",
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.client.post(
            LOGIN_URL,
            {
                "email": "ip-throttle-final@example.com",
                "password": "ClaveIncorrecta999",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(response.data["error"]["code"], "throttled")

    def test_login_account_throttling_returns_429(self):
        payload = {
            "email": "cuenta-limitada@example.com",
            "password": "ClaveIncorrecta999",
        }
        for _ in range(5):
            response = self.client.post(LOGIN_URL, payload, format="json")
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.client.post(LOGIN_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(response.data["error"]["code"], "throttled")

    def test_login_account_throttling_normalizes_email(self):
        first = self.client.post(
            LOGIN_URL,
            {
                "email": "  Cuenta-Limitada@Example.COM  ",
                "password": "ClaveIncorrecta999",
            },
            format="json",
        )
        self.assertEqual(first.status_code, status.HTTP_401_UNAUTHORIZED)

        # The same account in a different case must consume the same bucket.
        for _ in range(4):
            response = self.client.post(
                LOGIN_URL,
                {
                    "email": "cuenta-limitada@example.com",
                    "password": "ClaveIncorrecta999",
                },
                format="json",
            )
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        response = self.client.post(
            LOGIN_URL,
            {
                "email": "CUENTA-LIMITADA@EXAMPLE.COM",
                "password": "ClaveIncorrecta999",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_registration_endpoint_is_not_enabled_in_phase_one(self):
        response = self.client.post(
            "/api/v1/auth/register/",
            {
                "full_name": "Laura Gómez",
                "email": "nueva@example.com",
                "password": "ClaveSegura123",
                "accept_terms": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    # ------------------------------------------------------------------
    # CSRF and refresh
    # ------------------------------------------------------------------

    def test_csrf_endpoint_sets_a_readable_cookie(self):
        response = self.client.get(CSRF_URL)

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        cookie = response.cookies[settings.CSRF_COOKIE_NAME]
        self.assertFalse(bool(cookie["httponly"]))
        self.assertEqual(cookie["path"], "/")
        self.assertTrue(cookie.value)

    def test_refresh_requires_csrf_cookie_and_header(self):
        login = self._login()
        csrf = login.cookies[settings.CSRF_COOKIE_NAME].value

        missing = self.client.post(REFRESH_URL)
        self.assertEqual(missing.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(missing.data["error"]["code"], "csrf_failed")

        invalid = self.client.post(
            REFRESH_URL,
            HTTP_X_CSRFTOKEN="token-invalido",
        )
        self.assertEqual(invalid.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(invalid.data["error"]["code"], "csrf_failed")

        valid = self.client.post(
            REFRESH_URL,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(valid.status_code, status.HTTP_200_OK)

    def test_refresh_rotates_blacklists_old_and_rejects_reuse(self):
        login = self._login()
        old_refresh = login.cookies[settings.REFRESH_COOKIE_NAME].value
        csrf = login.cookies[settings.CSRF_COOKIE_NAME].value
        old_jti = RefreshToken(old_refresh).payload["jti"]

        response = self.client.post(
            REFRESH_URL,
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            set(response.data),
            {"access", "token_type", "expires_in"},
        )
        self.assertNotIn("refresh", response.data)
        new_refresh = response.cookies[settings.REFRESH_COOKIE_NAME].value
        self.assertNotEqual(new_refresh, old_refresh)
        self.assertNotEqual(new_refresh, "")
        self.assertTrue(
            bool(response.cookies[settings.REFRESH_COOKIE_NAME]["httponly"])
        )

        # The old refresh token is no longer accepted.
        with self.assertRaises(TokenError):
            RefreshToken(old_refresh)

        self.assertTrue(
            BlacklistedToken.objects.filter(token__jti=old_jti).exists()
        )

        # Reusing the old cookie, even with a valid CSRF token, is rejected and
        # the stale cookie is cleared.
        reused_client = APIClient(enforce_csrf_checks=True)
        reused_client.cookies[settings.REFRESH_COOKIE_NAME] = old_refresh
        reused_client.cookies[settings.CSRF_COOKIE_NAME] = csrf
        reused = reused_client.post(
            REFRESH_URL,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(reused.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(reused.data["error"]["code"], "invalid_token")
        self.assertEqual(
            int(reused.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

    def test_refresh_with_invalid_or_expired_token_clears_cookie(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_response = csrf_client.get(CSRF_URL)
        csrf = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value

        csrf_client.cookies[settings.REFRESH_COOKIE_NAME] = "not-a-jwt"
        invalid = csrf_client.post(REFRESH_URL, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(invalid.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(invalid.data["error"]["code"], "invalid_token")
        self.assertEqual(
            int(invalid.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

        expired_refresh = RefreshToken.for_user(self.user)
        expired_refresh.set_exp(
            from_time=timezone.now() - timedelta(days=8),
            lifetime=timedelta(seconds=1),
        )
        expired_client = APIClient(enforce_csrf_checks=True)
        expired_client.cookies[settings.REFRESH_COOKIE_NAME] = str(expired_refresh)
        expired_client.cookies[settings.CSRF_COOKIE_NAME] = csrf
        expired = expired_client.post(REFRESH_URL, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(expired.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(expired.data["error"]["code"], "invalid_token")
        self.assertEqual(
            int(expired.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

    # ------------------------------------------------------------------
    # Logout and blacklist
    # ------------------------------------------------------------------

    def test_logout_requires_csrf_and_revokes_refresh(self):
        login = self._login()
        old_refresh = login.cookies[settings.REFRESH_COOKIE_NAME].value
        csrf = login.cookies[settings.CSRF_COOKIE_NAME].value

        missing = self.client.post(LOGOUT_URL)
        self.assertEqual(missing.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(missing.data["error"]["code"], "csrf_failed")

        response = self.client.post(LOGOUT_URL, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(response.content, b"")
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

        with self.assertRaises(TokenError):
            RefreshToken(old_refresh)

        client = APIClient(enforce_csrf_checks=True)
        client.cookies[settings.REFRESH_COOKIE_NAME] = old_refresh
        client.cookies[settings.CSRF_COOKIE_NAME] = csrf
        refresh = client.post(REFRESH_URL, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(refresh.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(refresh.data["error"]["code"], "invalid_token")

    def test_logout_without_refresh_cookie_returns_invalid_token(self):
        csrf_response = self.client.get(CSRF_URL)
        csrf = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value

        response = self.client.post(LOGOUT_URL, HTTP_X_CSRFTOKEN=csrf)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["error"]["code"], "invalid_token")
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

    # ------------------------------------------------------------------
    # Profile
    # ------------------------------------------------------------------

    def test_profile_requires_authentication(self):
        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            response.data["error"]["code"],
            "authentication_required",
        )

    def test_profile_get_returns_contract_user_resource(self):
        access = self._login_and_get_access()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.get(ME_URL)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            set(response.data),
            {
                "id",
                "email",
                "full_name",
                "is_active",
                "terms_accepted_at",
                "date_joined",
                "updated_at",
            },
        )
        self.assertEqual(response.data["id"], str(self.user.id))
        self.assertNotIn("is_staff", response.data)
        self.assertNotIn("is_superuser", response.data)
        self.assertNotIn("password", response.data)

    def test_profile_patch_only_allows_full_name(self):
        access = self._login_and_get_access()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.patch(
            ME_URL,
            {"full_name": "  Laura Gómez Restrepo  "},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["full_name"],
            "Laura Gómez Restrepo",
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, "Laura Gómez Restrepo")

        prohibited_values = {
            "email": "otro@example.com",
            "password": "OtraClave123",
            "is_active": False,
            "is_staff": True,
            "is_superuser": True,
            "terms_accepted_at": "2020-01-01T00:00:00Z",
            "anonymized_at": "2020-01-01T00:00:00Z",
            "deactivated_at": "2020-01-01T00:00:00Z",
        }
        for field, value in prohibited_values.items():
            response = self.client.patch(
                ME_URL,
                {field: value},
                format="json",
            )
            self.assertEqual(
                response.status_code,
                status.HTTP_400_BAD_REQUEST,
                field,
            )
            self.assertEqual(
                response.data["error"]["code"],
                "validation_error",
                field,
            )
            self.assertIn(field, response.data["error"].get("details", {}))

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "laura@example.com")
        self.assertTrue(self.user.is_active)
        self.assertFalse(self.user.is_staff)
        self.assertFalse(self.user.is_superuser)
        self.assertIsNone(self.user.deactivated_at)
        self.assertIsNone(self.user.anonymized_at)

    def test_profile_patch_rejects_empty_or_forbidden_payload(self):
        access = self._login_and_get_access()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        empty = self.client.patch(ME_URL, {}, format="json")
        self.assertEqual(empty.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(empty.data["error"]["code"], "validation_error")

        forbidden_with_name = self.client.patch(
            ME_URL,
            {
                "full_name": "Nombre que no debe guardarse",
                "email": "otro@example.com",
            },
            format="json",
        )
        self.assertEqual(
            forbidden_with_name.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, "Laura Gómez")

    def test_profile_isolation_between_users(self):
        client_a = APIClient(enforce_csrf_checks=True)
        client_b = APIClient(enforce_csrf_checks=True)
        access_a = self._login_and_get_access(
            client=client_a,
            email=self.user.email,
        )
        access_b = self._login_and_get_access(
            client=client_b,
            email=self.other_user.email,
        )

        client_a.credentials(HTTP_AUTHORIZATION=f"Bearer {access_a}")
        client_b.credentials(HTTP_AUTHORIZATION=f"Bearer {access_b}")

        response_a = client_a.get(ME_URL)
        response_b = client_b.get(ME_URL)
        self.assertEqual(response_a.data["id"], str(self.user.id))
        self.assertEqual(response_b.data["id"], str(self.other_user.id))
        self.assertNotEqual(response_a.data["email"], response_b.data["email"])

        client_a.patch(
            ME_URL,
            {"full_name": "Laura Modificada"},
            format="json",
        )
        self.other_user.refresh_from_db()
        self.assertEqual(self.other_user.full_name, "Carlos Pérez")

    # ------------------------------------------------------------------
    # Account lifecycle and access-token invalidation
    # ------------------------------------------------------------------

    def test_password_change_revokes_refresh_tokens_and_reauthenticates(self):
        login = self._login()
        access = login.data["access"]
        old_refresh = login.cookies[settings.REFRESH_COOKIE_NAME].value
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        wrong = self.client.post(
            PASSWORD_URL,
            {
                "current_password": "Incorrecta999",
                "new_password": self.new_password,
            },
            format="json",
        )
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(wrong.data["error"]["code"], "reauth_failed")

        response = self.client.post(
            PASSWORD_URL,
            {
                "current_password": self.password,
                "new_password": self.new_password,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

        with self.assertRaises(TokenError):
            RefreshToken(old_refresh)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.new_password))
        self.assertFalse(self.user.check_password(self.password))

    def test_deactivation_revokes_refresh_and_rejects_access_token(self):
        login = self._login()
        access = login.data["access"]
        old_refresh = login.cookies[settings.REFRESH_COOKIE_NAME].value
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.post(
            DEACTIVATE_URL,
            {"current_password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

        with self.assertRaises(TokenError):
            RefreshToken(old_refresh)

        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(self.user.deactivated_at)

        access_check = APIClient(enforce_csrf_checks=True)
        access_check.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        profile = access_check.get(ME_URL)
        self.assertEqual(profile.status_code, status.HTTP_401_UNAUTHORIZED)

        login_again = APIClient(enforce_csrf_checks=True)
        login_response = login_again.post(
            LOGIN_URL,
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        self.assertEqual(
            login_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_delete_account_anonymizes_and_preserves_user_row(self):
        login = self._login()
        access = login.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.delete(
            ME_URL,
            {
                "current_password": self.password,
                "confirm": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

        self.user.refresh_from_db()
        self.assertEqual(self.user.full_name, "Usuario eliminado")
        self.assertTrue(
            self.user.email.startswith(f"deleted-{self.user.id}@")
        )
        self.assertTrue(self.user.email.endswith("@example.invalid"))
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(self.user.deactivated_at)
        self.assertIsNotNone(self.user.anonymized_at)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        login_again = APIClient(enforce_csrf_checks=True)
        login_response = login_again.post(
            LOGIN_URL,
            {"email": self.user.email, "password": self.password},
            format="json",
        )
        self.assertEqual(
            login_response.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_password_change_invalidates_previous_access_token(self):
        login = self._login()
        old_access = login.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")

        response = self.client.post(
            PASSWORD_URL,
            {
                "current_password": self.password,
                "new_password": self.new_password,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        stale = APIClient(enforce_csrf_checks=True)
        stale.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
        profile = stale.get(ME_URL)
        self.assertEqual(profile.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(profile.data["error"]["code"], "invalid_token")

        new_login = APIClient(enforce_csrf_checks=True).post(
            LOGIN_URL,
            {
                "email": self.user.email,
                "password": self.new_password,
            },
            format="json",
        )
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)

    def test_refresh_inactive_user_is_rejected(self):
        refresh = RefreshToken.for_user(self.inactive_user)
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_response = csrf_client.get(CSRF_URL)
        csrf = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value
        csrf_client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)
        csrf_client.cookies[settings.CSRF_COOKIE_NAME] = csrf

        response = csrf_client.post(REFRESH_URL, HTTP_X_CSRFTOKEN=csrf)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["error"]["code"], "invalid_token")
        self.assertEqual(
            int(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"]),
            0,
        )

    def test_refresh_anonymized_user_is_rejected(self):
        refresh = RefreshToken.for_user(self.anonymized_user)
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_response = csrf_client.get(CSRF_URL)
        csrf = csrf_response.cookies[settings.CSRF_COOKIE_NAME].value
        csrf_client.cookies[settings.REFRESH_COOKIE_NAME] = str(refresh)
        csrf_client.cookies[settings.CSRF_COOKIE_NAME] = csrf

        response = csrf_client.post(REFRESH_URL, HTTP_X_CSRFTOKEN=csrf)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["error"]["code"], "invalid_token")

    def test_new_password_validation_is_enforced(self):
        access = self._login_and_get_access()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.post(
            PASSWORD_URL,
            {
                "current_password": self.password,
                "new_password": "password",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertIn(
            "new_password",
            response.data["error"].get("details", {}),
        )

    def test_delete_account_requires_explicit_confirmation(self):
        access = self._login_and_get_access()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        response = self.client.delete(
            ME_URL,
            {
                "current_password": self.password,
                "confirm": False,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertIsNone(self.user.anonymized_at)

    def test_account_endpoints_require_authentication(self):
        unauthenticated = APIClient(enforce_csrf_checks=True)

        self.assertEqual(
            unauthenticated.get(ME_URL).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            unauthenticated.post(
                PASSWORD_URL,
                {
                    "current_password": self.password,
                    "new_password": self.new_password,
                },
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            unauthenticated.post(
                DEACTIVATE_URL,
                {"current_password": self.password},
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(
            unauthenticated.delete(
                ME_URL,
                {
                    "current_password": self.password,
                    "confirm": True,
                },
                format="json",
            ).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _login(self, *, client=None, email=None, password=None):
        return (client or self.client).post(
            LOGIN_URL,
            {
                "email": email or self.user.email,
                "password": password or self.password,
            },
            format="json",
        )

    def _login_and_get_access(self, *, client=None, email=None):
        response = self._login(client=client, email=email)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data["access"]
