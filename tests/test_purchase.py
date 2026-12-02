from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.inventory.models import Material, Purchase, PurchaseLine, RawMovement, Supplier
from apps.inventory.services import post_purchase, void_purchase


class PurchaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.supplier = Supplier.objects.create(name="Demo textiles")
        cls.material = Material.objects.create(name="Fabric", sku="FAB", base_unit="g")

    def purchase(self, reference, *lines):
        purchase = Purchase.objects.create(
            reference=reference, supplier=self.supplier, business_date=date(2025, 1, 1),
        )
        for quantity, unit, price in lines:
            PurchaseLine.objects.create(
                purchase=purchase, material=self.material, input_quantity=Decimal(quantity),
                input_unit=unit, price_per_input_unit=Decimal(price),
            )
        return purchase

    def test_receipt_posts_canonical_quantity_and_exact_value_once(self):
        first = self.purchase("PO-1", ("100", "g", "10000"))
        second = self.purchase("PO-2", ("50", "g", "12000"))
        post_purchase(first.pk, actor=None)
        post_purchase(second.pk, actor=None)
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_microunits, 150_000_000)
        self.assertEqual(self.material.value_minor, 160_000_000)
        self.assertEqual(RawMovement.objects.count(), 2)
        with self.assertRaises(ValidationError):
            post_purchase(second.pk, actor=None)

    def test_receipt_rolls_back_on_incompatible_line(self):
        purchase = self.purchase("PO-3", ("1", "kg", "10000"), ("1", "m", "10"))
        with self.assertRaises(ValidationError):
            post_purchase(purchase.pk, actor=None)
        purchase.refresh_from_db()
        self.material.refresh_from_db()
        self.assertEqual(purchase.status, Purchase.Status.DRAFT)
        self.assertEqual(self.material.stock_microunits, 0)
        self.assertEqual(RawMovement.objects.count(), 0)
        self.assertFalse(purchase.lines.filter(cost_minor__isnull=False).exists())

    def test_only_latest_receipt_can_reverse_and_preserves_history(self):
        first = self.purchase("PO-4", ("1", "kg", "10000"))
        second = self.purchase("PO-5", ("50", "g", "50"), ("20", "g", "20"))
        post_purchase(first.pk, actor=None)
        post_purchase(second.pk, actor=None)
        with self.assertRaises(ValidationError):
            void_purchase(first.pk, actor=None, business_date=date(2025, 1, 2), reason="Correction")
        void_purchase(second.pk, actor=None, business_date=date(2025, 1, 2), reason="Correction")
        self.material.refresh_from_db()
        self.assertEqual(self.material.stock_microunits, 1_000_000_000)
        self.assertEqual(self.material.value_minor, 1_000_000)
        self.assertEqual(RawMovement.objects.filter(reversal_of__isnull=False).count(), 2)
        self.assertEqual(RawMovement.objects.filter(reversal_of__isnull=True).count(), 3)
