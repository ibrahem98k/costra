from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import LoginThrottle


class AuthTests(TestCase):
    password = "Test-river-Fabric-627"

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(username="admin", password=cls.password)

    def test_private_routes_redirect_anonymous_users(self):
        for name in ("workspace", "password_change"):
            with self.subTest(name=name):
                path = reverse(name)
                self.assertRedirects(self.client.get(path), f"/login/?next={path}")

    def test_sign_in_and_sign_out(self):
        credentials = {"username": "admin", "password": self.password}
        self.assertRedirects(self.client.post(reverse("login"), credentials), "/")
        self.assertContains(self.client.get("/"), "No completed production batches yet.")
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.assertRedirects(self.client.get("/"), "/login/?next=/")

    def test_login_and_logout_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("login"), {"username": "admin", "password": self.password})
        self.assertContains(response, "Access denied", status_code=403)
        client.force_login(self.user)
        self.assertEqual(client.post(reverse("logout")).status_code, 403)

    def test_login_limit_expires_and_ignores_username_changes(self):
        for attempt in range(5):
            response = self.client.post(reverse("login"), {"username": f"attempt-{attempt}", "password": "bad"})
            self.assertContains(response, "correct username and password")
        credentials = {"username": "admin", "password": self.password}
        response = self.client.post(reverse("login"), credentials)
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response["Retry-After"]), 0)
        LoginThrottle.objects.update(blocked_until=timezone.now() - timedelta(seconds=1))
        self.assertRedirects(self.client.post(reverse("login"), credentials), "/")
        self.assertFalse(LoginThrottle.objects.exists())

    def test_password_change_validates_current_password_and_preserves_session(self):
        self.client.force_login(self.user)
        new = "Other-fabric-Windows-926"
        data = {"old_password": "wrong", "new_password1": new, "new_password2": new}
        self.assertContains(self.client.post(reverse("password_change"), data), "incorrectly")
        data["old_password"] = self.password
        self.assertRedirects(self.client.post(reverse("password_change"), data), "/")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))

    def test_setup_preserves_existing_account(self):
        with patch("apps.core.management.commands.setup_admin.getpass") as prompt:
            call_command("setup_admin", username="other", stdout=StringIO())
        prompt.assert_not_called()
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_setup_creates_first_account_and_resets_same_account(self):
        self.user.delete()
        with patch("apps.core.management.commands.setup_admin.getpass", side_effect=[self.password] * 2):
            call_command("setup_admin", username="owner", stdout=StringIO())
        user = get_user_model().objects.get()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password(self.password))

        updated = "Strong-Thread-90107"
        with patch("apps.core.management.commands.setup_admin.getpass", side_effect=[updated] * 2):
            call_command("setup_admin", reset=True, stdout=StringIO())
        user.refresh_from_db()
        self.assertTrue(user.check_password(updated))
        self.assertEqual(user.username, "owner")

    def test_missing_page_uses_local_error_template(self):
        self.assertContains(self.client.get("/missing/"), "Page unavailable", status_code=404)
