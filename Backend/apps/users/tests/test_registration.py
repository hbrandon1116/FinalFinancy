"""Registration creates the account, terms and default categories atomically."""

from unittest import mock

from rest_framework import status
from rest_framework.test import APITestCase

from apps.categories.models import Category
from apps.categories.services import DEFAULT_CATEGORIES
from apps.common.tests.helpers import make_user
from apps.users.models import User

URL = "/api/v1/auth/register/"
PAYLOAD = {
    "full_name": "Laura Gómez",
    "email": "Nueva@Example.com",
    "password": "MiClaveSegura123",
    "accept_terms": True,
}


class RegistrationTests(APITestCase):
    def test_register_creates_user_terms_categories_and_session(self):
        response = self.client.post(URL, PAYLOAD, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["user"]["email"], "nueva@example.com")
        self.assertEqual(response.data["token_type"], "Bearer")
        self.assertIn("access", response.data)
        self.assertNotIn("refresh", response.data)
        self.assertIn("refresh_token", response.cookies)
        self.assertTrue(response.cookies["refresh_token"]["httponly"])

        user = User.objects.get(email="nueva@example.com")
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertEqual(
            Category.objects.filter(user=user).count(), len(DEFAULT_CATEGORIES)
        )
        self.assertTrue(
            Category.objects.filter(
                user=user, name="Alimentación", kind="expense",
                rule_503020_group="needs",
            ).exists()
        )

    def test_terms_must_be_accepted(self):
        response = self.client.post(
            URL, {**PAYLOAD, "accept_terms": False}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertFalse(User.objects.filter(email="nueva@example.com").exists())

    def test_duplicate_email_is_409_case_insensitive(self):
        make_user("nueva@example.com")
        response = self.client.post(URL, PAYLOAD, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["error"]["code"], "duplicate_resource")

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            URL, {**PAYLOAD, "password": "12345678"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_client_cannot_set_terms_date(self):
        self.client.post(
            URL,
            {**PAYLOAD, "terms_accepted_at": "2001-01-01T00:00:00Z"},
            format="json",
        )
        user = User.objects.get(email="nueva@example.com")
        self.assertGreater(user.terms_accepted_at.year, 2020)

    def test_failure_creating_categories_rolls_back_the_account(self):
        with mock.patch(
            "apps.categories.services.create_default_categories",
            side_effect=RuntimeError("boom"),
        ):
            self.client.raise_request_exception = False
            response = self.client.post(URL, PAYLOAD, format="json")
        self.assertEqual(response.status_code, 500)
        self.assertFalse(User.objects.filter(email="nueva@example.com").exists())

    def test_new_user_can_use_the_categories_endpoint_immediately(self):
        response = self.client.post(URL, PAYLOAD, format="json")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        listing = self.client.get("/api/v1/categories/?page_size=100")
        self.assertEqual(listing.data["count"], len(DEFAULT_CATEGORIES))
