from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from apps.catalog.models import Category, Product, Variant
from apps.inventory.models import LowStockAlert, Material, Purchase, RawMovement, Supplier


class CatalogInventoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user("owner")
        cls.category = Category.objects.create(name="Hoodies")

    def setUp(self):
        self.client.force_login(self.admin)

    def product_data(self):
        return {
            "name": "Classic Zip", "sku": "ZIP-1", "category": self.category.pk,
            "garment_type": "Hoodie", "default_price": "25000.50", "active": "on",
        }

    def test_product_image_is_reencoded_protected_and_removable(self):
        content = BytesIO()
        Image.new("RGB", (20, 10), "blue").save(content, "JPEG")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with self.settings(MEDIA_ROOT=temp.name):
            data = self.product_data()
            data["image"] = SimpleUploadedFile("garment.jpg", content.getvalue(), content_type="image/jpeg")
            response = self.client.post(reverse("product_new"), data)
            product = Product.objects.get()
            self.assertRedirects(response, reverse("product_detail", args=[product.pk]))
            self.assertEqual(product.default_price_minor, 2_500_050)
            image_url = reverse("product_image", args=[product.pk])
            response = self.client.get(image_url)
            self.assertTrue(b"".join(response.streaming_content).startswith(b"\x89PNG\r\n\x1a\n"))
            self.client.logout()
            self.assertEqual(self.client.get(image_url).status_code, 302)
            self.client.force_login(self.admin)
            self.client.post(reverse("product_edit", args=[product.pk]), self.product_data())
            product.refresh_from_db()
            self.assertTrue(product.image)
            self.client.post(reverse("product_edit", args=[product.pk]), {**self.product_data(), "image-clear": "on"})
            product.refresh_from_db()
            self.assertFalse(product.image)
            self.assertContains(self.client.get(reverse("product_detail", args=[product.pk])), "garment.svg")

    def test_rejects_disguised_upload(self):
        data = self.product_data()
        data["image"] = SimpleUploadedFile("fake.png", b"<html>fake</html>", content_type="image/png")
        self.assertContains(self.client.post(reverse("product_new"), data), "Choose a valid PNG")
        self.assertFalse(Product.objects.exists())

    def test_catalog_filters_and_archive_keep_variants(self):
        product = Product.objects.create(
            category=self.category, name="Classic Zip", sku="ZIP-1", garment_type="Hoodie",
            default_price_minor=2_500_050,
        )
        url = reverse("variant_new", args=[product.pk])
        data = {"sku": "ZIP-BLACK-M", "color": "Black", "size": "M", "stock_threshold": 2, "active": "on"}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        duplicate = {**data, "sku": "ZIP-B-M", "color": "BLACK"}
        self.assertContains(self.client.post(url, duplicate), "already has a variant")
        self.assertEqual(Variant.objects.count(), 1)
        archived = self.product_data()
        archived.pop("active")
        self.client.post(reverse("product_edit", args=[product.pk]), archived)
        self.assertEqual(Variant.objects.count(), 1)
        self.assertFalse(LowStockAlert.objects.filter(resolved_at__isnull=True).exists())
        self.assertContains(self.client.get(reverse("products"), {"status": "archived", "q": "ZIP"}), "Classic Zip")
        self.assertNotContains(self.client.get(reverse("products"), {"status": "active"}), "Classic Zip")

    def test_purchase_http_flow_and_alert_resolution(self):
        self.client.post(reverse("material_new"), {
            "name": "Cotton", "sku": "CTN", "category": "Fabric", "base_unit": "g", "cost_component": "materials",
            "reorder_quantity": "150", "active": "on",
        })
        material = Material.objects.get()
        self.assertEqual(LowStockAlert.objects.filter(resolved_at__isnull=True).count(), 1)
        self.client.post(reverse("supplier_new"), {"name": "Fictional Textiles", "active": "on"})
        supplier = Supplier.objects.get()
        response = self.client.post(reverse("purchase_new"), {
            "reference": "PO-WEB", "supplier": supplier.pk, "business_date": "2025-02-01",
            "lines-TOTAL_FORMS": 1, "lines-INITIAL_FORMS": 0,
            "lines-0-material": material.pk, "lines-0-input_quantity": "1",
            "lines-0-input_unit": "kg", "lines-0-price_per_input_unit": "10000",
        })
        purchase = Purchase.objects.get()
        detail = reverse("purchase_detail", args=[purchase.pk])
        self.assertRedirects(response, detail)
        self.assertFalse(RawMovement.objects.exists())
        post = reverse("purchase_action", args=[purchase.pk, "post"])
        self.assertEqual(self.client.get(post).status_code, 405)
        self.assertRedirects(self.client.post(post), detail)
        self.assertContains(self.client.get(detail), "10,000 IQD")
        self.assertContains(self.client.get(reverse("materials")), "1000 g")
        self.assertContains(self.client.get(reverse("stock_movements")), "PO-WEB")
        self.assertNotContains(self.client.get(reverse("low_stock")), ">Cotton<")
        self.assertEqual(LowStockAlert.objects.filter(resolved_at__isnull=True).count(), 0)

        material_edit = reverse("material_edit", args=[material.pk])
        self.client.post(material_edit, {
            "name": "Cotton", "sku": "CTN", "category": "Fabric", "base_unit": "piece", "cost_component": "materials",
            "reorder_quantity": "150", "active": "on",
        })
        material.refresh_from_db()
        self.assertEqual(material.base_unit, "g")
        self.assertEqual(material.stock_microunits, 1_000_000_000)
        self.assertRedirects(self.client.post(reverse("purchase_action", args=[purchase.pk, "void"]), {
            "business_date": date(2025, 2, 2), "reason": "Duplicate supplier document",
        }), detail)
        self.assertContains(self.client.get(reverse("low_stock")), ">Cotton<")
        self.assertEqual(LowStockAlert.objects.filter(resolved_at__isnull=True).count(), 1)
        self.assertEqual(LowStockAlert.objects.count(), 2)
        self.assertEqual(sum(RawMovement.objects.values_list("value_delta_minor", flat=True)), 0)
