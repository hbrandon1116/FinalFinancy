from rest_framework import status
from rest_framework.test import APITestCase

from apps.categories.models import Category
from apps.common.tests.helpers import auth_client, category, idem, make_user

URL = "/api/v1/categories/"


class CategoryAPITests(APITestCase):
    def setUp(self):
        self.user = make_user("laura@example.com")
        self.other = make_user("carlos@example.com", "Carlos Pérez")
        self.client = auth_client(self.user)

    def test_requires_authentication(self):
        from rest_framework.test import APIClient

        self.assertEqual(
            APIClient().get(URL).status_code, status.HTTP_401_UNAUTHORIZED
        )

    def test_list_only_own_categories_with_filters(self):
        response = self.client.get(URL, {"kind": "income", "page_size": 100})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 5)
        self.assertTrue(all(c["kind"] == "income" for c in response.data["results"]))

        found = self.client.get(URL, {"search": "alimen"})
        self.assertEqual([c["name"] for c in found.data["results"]], ["Alimentación"])

        desc = self.client.get(URL, {"ordering": "-name", "kind": "expense"})
        names = [c["name"] for c in desc.data["results"]]
        self.assertEqual(names, sorted(names, reverse=True))

    def test_create_trims_name_and_returns_resource(self):
        response = self.client.post(
            URL,
            {"name": "  Mascotas ", "kind": "expense", "rule_503020_group": "wants"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Mascotas")
        self.assertEqual(response.data["rule_503020_group"], "wants")
        self.assertTrue(response.data["created_at"].endswith("Z"))

    def test_duplicate_name_same_kind_is_409_case_insensitive(self):
        response = self.client.post(
            URL, {"name": "alimentación", "kind": "expense"}, format="json"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"]["code"], "duplicate_resource")

    def test_same_name_in_other_kind_is_allowed(self):
        response = self.client.post(
            URL, {"name": "Alimentación", "kind": "income"}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_other_users_may_reuse_names(self):
        self.assertTrue(
            Category.objects.filter(user=self.other, name="Salario").exists()
        )

    def test_income_category_cannot_have_a_group(self):
        response = self.client.post(
            URL,
            {"name": "Bonos", "kind": "income", "rule_503020_group": "needs"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_invalid_name_and_kind(self):
        self.assertEqual(
            self.client.post(URL, {"name": "A", "kind": "expense"}, format="json").status_code,
            400,
        )
        self.assertEqual(
            self.client.post(URL, {"name": "Valida", "kind": "savings"}, format="json").status_code,
            400,
        )

    def test_patch_name_and_group_but_never_kind(self):
        cat = category(self.user, "Servicios")
        ok = self.client.patch(
            f"{URL}{cat.id}/",
            {"name": "Servicios públicos", "rule_503020_group": "wants"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["rule_503020_group"], "wants")

        bad = self.client.patch(f"{URL}{cat.id}/", {"kind": "income"}, format="json")
        self.assertEqual(bad.status_code, 400)
        cat.refresh_from_db()
        self.assertEqual(cat.kind, "expense")

    def test_patch_duplicate_name_is_409(self):
        cat = category(self.user, "Servicios")
        response = self.client.patch(
            f"{URL}{cat.id}/", {"name": "Transporte"}, format="json"
        )
        self.assertEqual(response.status_code, 409)

    def test_other_users_category_is_404(self):
        foreign = category(self.other, "Salud")
        self.assertEqual(self.client.get(f"{URL}{foreign.id}/").status_code, 404)
        self.assertEqual(
            self.client.patch(f"{URL}{foreign.id}/", {"name": "X Y"}, format="json").status_code,
            404,
        )
        self.assertEqual(self.client.delete(f"{URL}{foreign.id}/").status_code, 404)
        self.assertTrue(Category.objects.filter(pk=foreign.pk).exists())

    def test_delete_unused_category_and_in_use_category(self):
        unused = category(self.user, "Ventas", "income")
        self.assertEqual(self.client.delete(f"{URL}{unused.id}/").status_code, 204)

        used = category(self.user, "Alimentación")
        headers, _ = idem()
        created = self.client.post(
            "/api/v1/movements/",
            {
                "movement_type": "expense",
                "amount": "1000.00",
                "description": "Pan",
                "category_id": str(used.id),
            },
            format="json",
            **headers,
        )
        self.assertEqual(created.status_code, 201)
        blocked = self.client.delete(f"{URL}{used.id}/")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.data["error"]["code"], "resource_in_use")
        self.assertTrue(Category.objects.filter(pk=used.pk).exists())
