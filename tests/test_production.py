from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product, Variant
from apps.inventory.models import Material, Purchase, PurchaseLine, RawMovement, Supplier
from apps.inventory.services import post_purchase
from apps.production.models import Batch, BatchLoss, BatchMaterial, FinishedMovement, RecipeLine
from apps.production.services import complete_batch, void_batch


class ProductionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("producer")
        category = Category.objects.create(name="Garments")
        product = Product.objects.create(
            category=category, name="Crewneck", sku="CRW", garment_type="Sweatshirt", default_price_minor=2_500_000,
        )
        cls.variant = Variant.objects.create(product=product, sku="CRW-B-M", color="Black", size="M")
        cls.material = Material.objects.create(name="Cotton", sku="CTN", base_unit="g")
        cls.supplier = Supplier.objects.create(name="Sample Supplier")
        cls.recipe = RecipeLine.objects.create(variant=cls.variant, material=cls.material, microunits_per_item=10_000_000)

    def receipt(self, reference="PO", day=1, price="10000"):
        purchase = Purchase.objects.create(
            reference=reference, supplier=self.supplier, business_date=date(2025, 1, day),
        )
        PurchaseLine.objects.create(
            purchase=purchase, material=self.material, input_quantity=Decimal("1"),
            input_unit="kg", price_per_input_unit=Decimal(price),
        )
        post_purchase(purchase.pk, actor=self.user)

    def batch(self, *, defects=2, quantity=200_000_000):
        batch = Batch.objects.create(
            code="B-1", variant=self.variant, business_date=date(2025, 1, 2),
            planned_units=20, produced_units=20, defective_units=defects, sellable_units=20 - defects,
            labor_minor=29_800_000,
        )
        BatchMaterial.objects.create(batch=batch, material=self.material, used_microunits=quantity)
        return batch

    def test_partial_defects_cost_and_immutable_recipe_snapshot(self):
        self.receipt()
        batch = complete_batch(self.batch().pk, actor=self.user)
        self.assertEqual(batch.on_hand, 18)
        self.assertEqual(batch.total_cost_minor, 30_000_000)
        self.assertEqual(batch.stock_value_minor, 30_000_000)
        self.assertEqual(batch.materials.get().cost_minor, 200_000)
        self.assertEqual(batch.materials.get().planned_microunits, 200_000_000)
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_microunits, 800_000_000)
        self.assertEqual(self.material.value_minor, 800_000)
        self.recipe.microunits_per_item = 20_000_000
        self.recipe.save()
        batch.refresh_from_db()
        self.assertEqual(batch.recipe_snapshot[0]["microunits_per_item"], 10_000_000)
        self.assertEqual(FinishedMovement.objects.get(batch=batch).units_delta, 18)
        with self.assertRaises(ValidationError):
            complete_batch(batch.pk, actor=self.user)

    def test_all_defective_loss_and_safe_void(self):
        self.receipt()
        batch = complete_batch(self.batch(defects=20).pk, actor=self.user)
        self.assertEqual(batch.on_hand, 0)
        self.assertEqual(batch.stock_value_minor, 0)
        self.assertFalse(batch.movements.exists())
        self.assertEqual(BatchLoss.objects.get(batch=batch).amount_minor, 30_000_000)
        void_batch(batch.pk, actor=self.user, business_date=date(2025, 1, 3), reason="Duplicate batch")
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_microunits, 1_000_000_000)
        self.assertEqual(self.material.value_minor, 1_000_000)
        self.assertEqual(BatchLoss.objects.get(batch=batch).reversal_date, date(2025, 1, 3))

    def test_weighted_average_after_partial_issue_and_inventory_exhaustion(self):
        self.receipt()
        first = complete_batch(self.batch().pk, actor=self.user)
        self.receipt(reference="PO-2", day=3, price="12000")
        self.material.refresh_from_db()
        self.assertEqual((self.material.stock_microunits, self.material.value_minor), (1_800_000_000, 2_000_000))
        second = Batch.objects.create(
            code="B-2", variant=self.variant, business_date=date(2025, 1, 4),
            planned_units=1, produced_units=1, sellable_units=1,
        )
        BatchMaterial.objects.create(batch=second, material=self.material, used_microunits=1_800_000_000)
        self.assertEqual(complete_batch(second.pk, actor=self.user).total_cost_minor, 2_000_000)
        self.material.refresh_from_db()
        self.assertEqual((self.material.stock_microunits, self.material.value_minor), (0, 0))
        first.refresh_from_db()
        self.assertEqual(first.total_cost_minor, 30_000_000)

    def test_rollback_and_refusal_to_void_after_later_activity(self):
        self.receipt()
        batch = self.batch()
        absent = Material.objects.create(name="Empty print dye", sku="DYE", base_unit="g")
        line = BatchMaterial.objects.create(batch=batch, material=absent, used_microunits=1_000_000)
        with self.assertRaisesMessage(ValidationError, "Insufficient stock for DYE"):
            complete_batch(batch.pk, actor=self.user)
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_microunits, 1_000_000_000)
        self.assertEqual(RawMovement.objects.count(), 1)
        self.assertFalse(batch.materials.filter(cost_minor__isnull=False).exists())
        line.delete()
        complete_batch(batch.pk, actor=self.user)
        self.receipt(reference="PO-LATER", day=3)
        with self.assertRaisesMessage(ValidationError, "subsequent stock activity"):
            void_batch(batch.pk, actor=self.user, business_date=date(2025, 1, 4), reason="Correction")

    def test_batch_draft_and_completion_routes(self):
        self.client.force_login(self.user)
        self.receipt()
        draft = self.client.post(reverse("batch_new"), {
            "code": "B-WEB", "variant": self.variant.pk, "business_date": "2025-01-02",
            "planned_units": "20", "produced_units": "20", "defective_units": "2",
            "labor": "298000", "lines-TOTAL_FORMS": 1, "lines-INITIAL_FORMS": 0,
            "lines-0-material": self.material.pk, "lines-0-quantity": "200",
        })
        self.assertEqual(draft.status_code, 302, draft.context and draft.context["form"].errors)
        batch = Batch.objects.get(code="B-WEB")
        self.assertContains(self.client.get(draft["Location"]), "Current recipe estimate")
        complete = self.client.post(reverse("batch_action", args=[batch.pk, "complete"]), follow=True)
        self.assertContains(complete, "16,666.67 IQD")
        self.assertContains(complete, "300,000 IQD")
        self.assertContains(self.client.get(reverse("finished_stock")), "B-WEB")
        self.assertRedirects(self.client.get(reverse("batch_edit", args=[batch.pk])), draft["Location"])

    def test_calculators_agree_with_reference_and_leave_database_untouched(self):
        self.client.force_login(self.user)
        cost = self.client.post(reverse("cost_calculator"), {
            "produced": "20", "defective": "2", "materials": "10000", "printing": "0",
            "packaging": "0", "labor": "100000", "other": "0", "price": "25000",
        })
        self.assertContains(cost, "16,666.67 IQD")
        self.assertContains(cost, "150,000 IQD")
        price = self.client.post(reverse("smart_pricing"), {"manual_cost": "15000", "margin": "40"})
        self.assertContains(price, "25,000 IQD")
        self.assertContains(price, "66.67%")
        self.assertFalse(Batch.objects.exists())
        self.assertFalse(RawMovement.objects.exists())
