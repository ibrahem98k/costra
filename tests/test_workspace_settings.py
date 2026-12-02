from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.core.models import BusinessProfile, WorkspacePreference
from apps.inventory.models import LowStockAlert, Material
from apps.inventory.services import sync_material_alert


class WorkspaceSettingsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("admin")

    def test_search_redirects_anonymous_and_links_correct_results(self):
        category = Category.objects.create(name="Apparel")
        product = Product.objects.create(category=category, name="Thread sweatshirt", sku="THR",
                                         garment_type="Sweatshirt", default_price_minor=100)
        path = reverse("global_search")
        self.assertEqual(self.client.get(path, {"q": "thread"}).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(path, {"q": "thread"})
        self.assertContains(response, "Thread sweatshirt")
        self.assertContains(response, reverse("product_detail", args=[product.pk]))
        self.assertContains(self.client.get(path, {"q": "missing"}), "No results found.")

    def test_tour_can_be_skipped_and_replayed(self):
        self.client.force_login(self.user)
        tour = reverse("onboarding")
        self.assertContains(self.client.get(tour), "Step 1 of 6")
        self.assertContains(self.client.get("/"), "Take the workspace tour")
        self.assertRedirects(self.client.post(tour), "/")
        self.assertTrue(WorkspacePreference.objects.filter(user=self.user, onboarding_completed_at__isnull=False).exists())
        self.assertNotContains(self.client.get("/"), "Take the workspace tour")
        self.assertContains(self.client.get(tour), "Skip tour")

    def test_settings_and_alert_read_state(self):
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(reverse("settings_home"), {
            "name": "Local sample", "default_variant_threshold": 2,
        }), reverse("settings_home"))
        self.assertEqual(BusinessProfile.objects.get().name, "Local sample")

        material = Material.objects.create(name="Demo cloth", sku="DEMO", base_unit="g")
        sync_material_alert(material)
        sync_material_alert(material)
        self.assertEqual(LowStockAlert.objects.count(), 1)
        self.assertContains(self.client.get(reverse("notifications")), "Demo cloth")
        self.assertRedirects(self.client.post(reverse("mark_notifications"), {"alert": "all"}), reverse("notifications"))
        self.assertIsNotNone(LowStockAlert.objects.get().read_at)
