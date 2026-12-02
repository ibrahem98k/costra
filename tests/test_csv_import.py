from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product
from apps.core.csv_import import SESSION_KEY
from apps.inventory.models import Material


class CsvImportTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("importer")
        self.client.force_login(self.user)

    def preview(self, kind, text):
        return self.client.post(reverse("import_csv"), {
            "kind": kind, "upload": SimpleUploadedFile("definitions.csv", text.encode("utf-8-sig")),
        })

    def confirm(self, token):
        return self.client.post(reverse("confirm_csv"), {"token": token})

    def test_preview_then_commit_once_with_exact_values(self):
        Category.objects.create(name="Hoodies")
        response = self.preview("products",
                                "name,sku,category,garment_type,default_price\nHoodie,H-01,Hoodies,Hoodie,25000.50")
        self.assertContains(response, "Confirm import")
        self.assertFalse(Product.objects.exists())
        token = self.client.session[SESSION_KEY]["token"]
        self.assertEqual(self.confirm("wrong-token").status_code, 302)
        self.assertFalse(Product.objects.exists())
        self.assertRedirects(self.confirm(token), reverse("import_csv"))
        self.assertEqual(Product.objects.get().default_price_minor, 2_500_050)
        self.assertEqual(self.confirm(token).status_code, 302)
        self.assertEqual(Product.objects.count(), 1)

    def test_preview_revalidation_is_atomic_and_create_only(self):
        content = ("name,sku,category,base_unit,cost_component,reorder_quantity\n"
                   "First,FA,Fabric,g,materials,10\nSecond,FB,Fabric,g,materials,20")
        self.assertContains(self.preview("materials", content), "Ready to create")
        Material.objects.create(name="Conflict", sku="fb", base_unit="g")
        response = self.confirm(self.client.session[SESSION_KEY]["token"])
        self.assertContains(response, "This SKU already exists.")
        self.assertEqual(list(Material.objects.values_list("sku", flat=True)), ["fb"])

    def test_invalid_variant_row_blocks_whole_file(self):
        category = Category.objects.create(name="Hoodies")
        product = Product.objects.create(category=category, name="Hoodie", sku="H-01",
                                         garment_type="Hoodie", default_price_minor=2_500_000)
        response = self.preview("variants", (
            "product_sku,sku,color,size,stock_threshold,override_price\n"
            "H-01,VAR1,Black,M,0,\nH-01,VAR2,BLACK,M,0,"
        ))
        self.assertContains(response, "occur more than once")
        self.assertNotContains(response, "Confirm import")
        self.confirm(self.client.session[SESSION_KEY]["token"])
        self.assertFalse(product.variants.exists())
