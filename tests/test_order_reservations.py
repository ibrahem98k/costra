from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.catalog.models import Category, Product, Variant
from apps.production.models import Batch, FinishedMovement
from apps.production.services import complete_batch
from apps.sales.models import Allocation, Order, OrderLine
from apps.sales.services import cancel_order, complete_order, confirm_order, release_order


class OrderReservationTests(TestCase):
    production_date = date(2025, 1, 1)
    sale_date = date(2025, 1, 2)

    @classmethod
    def setUpTestData(cls):
        category = Category.objects.create(name="Garments")
        product = Product.objects.create(
            category=category, name="Crewneck", sku="CRW", garment_type="Sweatshirt", default_price_minor=2_500_000,
        )
        cls.variant = Variant.objects.create(product=product, sku="CRW-B-M")
        cls.other_variant = Variant.objects.create(product=product, sku="CRW-G-M", color="Green")
        cls.first = cls.make_batch("B-1", cls.variant, 6)
        cls.second = cls.make_batch("B-2", cls.variant, 4, cost=1_650_000)
        cls.other = cls.make_batch("B-3", cls.other_variant, 10)

    @classmethod
    def make_batch(cls, code, variant, units, cost=1_500_000):
        batch = Batch.objects.create(
            code=code, variant=variant, business_date=cls.production_date,
            planned_units=units, produced_units=units, sellable_units=units,
            labor_minor=units * cost,
        )
        return complete_batch(batch.pk, actor=None)

    def order(self, number, units, *allocations):
        order = Order.objects.create(number=number, business_date=self.sale_date)
        line = OrderLine.objects.create(order=order, variant=self.variant, quantity=units, price_minor=2_500_000)
        for batch, quantity in allocations:
            Allocation.objects.create(line=line, batch=batch, quantity=quantity)
        return order

    def test_manual_reservation_release_reconfirm_cancel(self):
        order = self.order("S-1", 7, (self.first, 4), (self.second, 3))
        confirm_order(order.pk, actor=None, business_date=self.sale_date)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.on_hand, self.first.reserved, self.second.reserved), (6, 4, 3))
        with self.assertRaises(ValidationError):
            confirm_order(order.pk, actor=None, business_date=self.sale_date)
        self.assertEqual(release_order(order.pk, actor=None, business_date=self.sale_date).status, Order.Status.PENDING)
        confirm_order(order.pk, actor=None, business_date=self.sale_date)
        self.assertEqual(cancel_order(order.pk, actor=None, business_date=self.sale_date).status, Order.Status.CANCELLED)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.reserved, self.second.reserved), (0, 0))
        self.assertEqual(self.first.stock_value_minor, 9_000_000)
        self.assertEqual(FinishedMovement.objects.filter(kind=FinishedMovement.Kind.RESERVE).count(), 4)
        self.assertEqual(FinishedMovement.objects.filter(kind=FinishedMovement.Kind.RELEASE).count(), 4)

    def test_rejects_mismatched_batch_without_partial_reservation(self):
        order = self.order("S-2", 7, (self.first, 4), (self.other, 3))
        with self.assertRaisesMessage(ValidationError, "not a completed batch for"):
            confirm_order(order.pk, actor=None, business_date=self.sale_date)
        self.first.refresh_from_db()
        self.assertEqual(self.first.reserved, 0)
        self.assertFalse(FinishedMovement.objects.filter(kind=FinishedMovement.Kind.RESERVE).exists())

    def test_overlapping_order_and_missing_allocations(self):
        held = self.order("S-3", 6, (self.first, 6))
        confirm_order(held.pk, actor=None, business_date=self.sale_date)
        blocked = self.order("S-4", 1, (self.first, 1))
        with self.assertRaisesMessage(ValidationError, "does not have enough stock"):
            confirm_order(blocked.pk, actor=None, business_date=self.sale_date)
        incomplete = self.order("S-5", 4, (self.second, 3))
        with self.assertRaisesMessage(ValidationError, "Select batches for all 4 units"):
            confirm_order(incomplete.pk, actor=None, business_date=self.sale_date)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.reserved, self.second.reserved), (6, 0))

    def test_completed_order_uses_actual_batch_costs_and_freezes_invoice(self):
        order = self.order("S-6", 7, (self.first, 4), (self.second, 3))
        confirm_order(order.pk, actor=None, business_date=self.sale_date)
        completed = complete_order(order.pk, actor=None, business_date=self.sale_date)
        allocations = Allocation.objects.filter(line__order=order).order_by("batch_id")
        self.assertEqual(list(allocations.values_list("cost_minor", flat=True)), [6_000_000, 4_950_000])
        self.assertEqual(completed.invoice.total_minor, 17_500_000)
        self.assertEqual(completed.invoice.total_minor - sum(a.cost_minor for a in allocations), 6_550_000)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.on_hand, self.first.reserved, self.second.on_hand, self.second.reserved), (2, 0, 1, 0))
        product = self.variant.product
        product.name = "Renamed"
        product.default_price_minor = 500
        product.save()
        self.assertEqual(completed.invoice.snapshot["lines"][0]["name"], "Crewneck")
        self.assertEqual(completed.invoice.snapshot["lines"][0]["price_minor"], 2_500_000)
        with self.assertRaises(ValidationError):
            complete_order(order.pk, actor=None, business_date=self.sale_date)

    def test_invalid_transitions_and_free_sale_at_historical_cost(self):
        order = self.order("FREE", 1, (self.second, 1))
        order.lines.update(price_minor=0)
        for service in (release_order, complete_order):
            with self.assertRaises(ValidationError):
                service(order.pk, actor=None, business_date=self.sale_date)
        confirm_order(order.pk, actor=None, business_date=self.sale_date)
        posted = complete_order(order.pk, actor=None, business_date=self.sale_date)
        self.assertEqual(posted.invoice.total_minor, 0)
        self.assertEqual(Allocation.objects.get(line__order=order).cost_minor, 1_650_000)
        for service in (release_order, cancel_order, confirm_order):
            with self.assertRaises(ValidationError):
                service(order.pk, actor=None, business_date=self.sale_date)

    def test_sales_consume_exact_batch_value_including_rounding_residual(self):
        batch = Batch.objects.create(
            code="B-ROUND", variant=self.variant, business_date=self.production_date,
            planned_units=3, produced_units=3, sellable_units=3, labor_minor=6001, other_minor=3999,
        )
        complete_batch(batch.pk, actor=None)
        values = []
        for number in range(3):
            order = self.order(f"S-ROUND-{number}", 1, (batch, 1))
            confirm_order(order.pk, actor=None, business_date=self.sale_date)
            complete_order(order.pk, actor=None, business_date=self.sale_date)
            allocation = Allocation.objects.get(line__order=order)
            self.assertEqual(sum(allocation.cost_components.values()), allocation.cost_minor)
            values.append(allocation.cost_minor)
        self.assertEqual(values, [3333, 3334, 3333])
        batch.refresh_from_db()
        self.assertEqual((batch.on_hand, batch.stock_value_minor), (0, 0))
