"""Production settings fail-closed behavior.

These tests spawn a separate Django process because importing production
settings validates environment variables at import time.
"""

import os
import subprocess
import sys
import unittest

BACKEND_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

BASE_ENV = {
    "DJANGO_SETTINGS_MODULE": "config.settings.prod",
    "DJANGO_SECRET_KEY": "Q" * 48,
    "DATABASE_URL": "postgresql://demo:demo@example.com:5432/finanzaspro",
    "DJANGO_ALLOWED_HOSTS": "api.example.com",
    "CORS_ALLOWED_ORIGINS": "https://app.example.com",
    "CSRF_TRUSTED_ORIGINS": "https://app.example.com",
    "REFRESH_COOKIE_SECURE": "true",
}


def run_production_settings(overrides=None, removed=None):
    env = os.environ.copy()
    env.update(BASE_ENV)
    if overrides:
        env.update(overrides)
    if removed:
        for name in removed:
            env.pop(name, None)

    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup(); print('SETTINGS_OK')"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )


class ProductionSettingsTests(unittest.TestCase):
    def test_valid_configuration_imports(self):
        result = run_production_settings()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SETTINGS_OK", result.stdout)

    def test_refresh_cookie_must_be_secure(self):
        result = run_production_settings({"REFRESH_COOKIE_SECURE": "false"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("REFRESH_COOKIE_SECURE", result.stderr)

    def test_wildcard_allowed_hosts_are_rejected(self):
        result = run_production_settings({"DJANGO_ALLOWED_HOSTS": "*"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("comodines", result.stderr)

    def test_insecure_origins_are_rejected(self):
        result = run_production_settings(
            {"CORS_ALLOWED_ORIGINS": "http://app.example.com"}
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HTTPS", result.stderr)

    def test_missing_secret_key_is_rejected(self):
        result = run_production_settings(removed=["DJANGO_SECRET_KEY"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY", result.stderr)