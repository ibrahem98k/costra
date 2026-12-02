from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.catalog.models import Category, Product, Variant
from apps.inventory.models import Material
from apps.production.models import Batch
from apps.reports.periods import Period
from apps.finance.models import ProfitTarget
from apps.sales.models import Order, OrderLine


class SchemaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        category = Category.objects.create(name="Hoodies")
        cls.product = Product.objects.create(
            category=category, name="Hoodie", sku="H01", garment_type="Hoodie",
            default_price_minor=2_500_000,
        )
        cls.variant = Variant.objects.create(product=cls.product, sku="H01-B-M", color="Black", size="M")

    def test_variant_combination_must_be_unique(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Variant.objects.create(product=self.product, sku="H02", color="Black", size="M")

    def test_reserved_batch_stock_cannot_exceed_on_hand(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Batch.objects.create(
                code="B01", variant=self.variant, business_date=date(2026, 1, 1),
                planned_units=10, produced_units=10, sellable_units=10,
                on_hand=8, reserved=9, status=Batch.Status.COMPLETED,
            )

    def test_zero_raw_stock_cannot_have_positive_value(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Material.objects.create(sku="M01", name="Cloth", base_unit="g", value_minor=50)

    def test_previous_period_preserves_inclusive_length(self):
        period = Period(date(2026, 2, 1), date(2026, 2, 3))
        self.assertEqual(period.previous(), Period(date(2026, 1, 29), date(2026, 1, 31)))
        with self.assertRaises(ValueError):
            Period(period.end, period.start)

    def test_order_cannot_complete_without_effective_dates(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Order.objects.create(number="SALE-1", business_date=date(2026, 1, 1), status=Order.Status.COMPLETED)

    def test_discount_cannot_exceed_line_gross(self):
        order = Order.objects.create(number="SALE-2", business_date=date(2026, 1, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderLine.objects.create(
                order=order, variant=self.variant, quantity=2, price_minor=100, discount_minor=201,
            )

    def test_profit_target_is_keyed_to_first_day(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProfitTarget.objects.create(month=date(2026, 1, 2), amount_minor=100)
