from datetime import date
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.catalog.models import Category, Product, Variant
from apps.finance.models import Expense, ExpenseCategory
from apps.production.models import Batch
from apps.production.services import complete_batch
from apps.reports.financials import period_totals
from apps.reports.periods import Period
from apps.sales.models import Allocation, Order, OrderLine, Payment, ReturnLine
from apps.sales.services import complete_order, confirm_order
from apps.sales.settlement import order_balance, post_payment, post_return


class SettlementTests(TestCase):
    day = date(2025, 1, 2)

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="local")
        category = Category.objects.create(name="Garments")
        product = Product.objects.create(category=category, name="T-shirt", sku="TEE", garment_type="T-shirt",
                                         default_price_minor=2_500_000)
        cls.variant = Variant.objects.create(product=product, sku="TEE-M")
        batch = Batch.objects.create(
            code="POSTED-1", variant=cls.variant, business_date=cls.day, planned_units=2,
            produced_units=2, sellable_units=2, labor_minor=3_000_000,
        )
        cls.batch = complete_batch(batch.pk, actor=cls.user)

    def sold_order(self):
        order = Order.objects.create(number="ORDER-1", business_date=self.day)
        line = OrderLine.objects.create(
            order=order, variant=self.variant, quantity=2, price_minor=2_500_000, discount_minor=500_000,
        )
        allocation = Allocation.objects.create(line=line, batch=self.batch, quantity=2)
        confirm_order(order.pk, actor=self.user, business_date=self.day)
        return complete_order(order.pk, actor=self.user, business_date=self.day), allocation

    def payment(self, order, amount, *, direction="payment", key=None, **kwargs):
        return post_payment(order.pk, actor=self.user, amount_minor=amount, direction=direction,
                            business_date=self.day, method="Cash", reference="Counter entry",
                            posting_key=key or uuid4(), **kwargs)

    def test_restocked_and_damaged_returns_use_original_values_and_separate_cash(self):
        order, allocation = self.sold_order()
        self.assertEqual(order_balance(order).due, 4_500_000)
        self.payment(order, 4_500_000)
        for condition in (ReturnLine.Condition.RESTOCKABLE, ReturnLine.Condition.DAMAGED):
            entry = post_return(order.pk, actor=self.user, business_date=self.day, reason="Test return",
                                allocation_id=allocation.pk, quantity=1, condition=condition, posting_key=uuid4())
            self.assertEqual(entry.credit_note.total_minor, 2_250_000)
            line = entry.lines.get()
            self.assertEqual(line.cost_minor, 1_500_000)
            self.assertEqual(sum(line.cost_components.values()), line.cost_minor)
        self.batch.refresh_from_db()
        self.assertEqual((self.batch.on_hand, self.batch.stock_value_minor), (1, 1_500_000))
        self.assertEqual(order_balance(order).due, -4_500_000)
        with self.assertRaisesMessage(ValidationError, "Only 0 unit"):
            post_return(order.pk, actor=self.user, business_date=self.day, reason="Excess return",
                        allocation_id=allocation.pk, quantity=1, condition="damaged", posting_key=uuid4())
        with self.assertRaises(ValidationError):
            self.payment(order, 4_500_001, direction="refund")
        self.payment(order, 4_500_000, direction="refund")
        self.assertEqual(order_balance(order).due, 0)
        totals = period_totals(Period(self.day, self.day))
        self.assertEqual((totals.revenue, totals.cogs, totals.operating_profit), (0, 0, -1_500_000))

    def test_payment_duplicates_and_compensating_cash_entry(self):
        order, _ = self.sold_order()
        key = uuid4()
        entry = self.payment(order, 1_000_000, key=key)
        with self.assertRaisesMessage(ValidationError, "already posted"):
            self.payment(order, 1_000_000, key=key)
        self.payment(order, 1_000_000, direction="refund", compensates_id=entry.pk)
        self.assertEqual(order_balance(order).due, 4_500_000)
        self.assertEqual(Payment.objects.count(), 2)

    def test_order_and_expense_http_paths(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("order_new"), {"number": "S-WEB", "business_date": self.day})
        self.assertEqual(response.status_code, 302)
        order = Order.objects.get(number="S-WEB")
        self.assertRedirects(self.client.post(reverse("order_line_new", args=[order.pk]), {
            "variant": self.variant.pk, "quantity": 2, "price": 25000, "discount": 5000,
        }), reverse("allocation_form", args=[order.pk, OrderLine.objects.get(order=order).pk]))
        line = order.lines.get()
        self.client.post(reverse("allocation_form", args=[order.pk, line.pk]), {"batch": self.batch.pk, "quantity": 2})
        action = reverse("order_action", args=[order.pk])
        for name in ("confirm", "release"):
            self.assertEqual(self.client.post(action, {"business_date": self.day, "action": name}).status_code, 302)
        self.client.post(reverse("allocation_form", args=[order.pk, line.pk]), {"batch": self.batch.pk, "quantity": 2})
        self.assertEqual(line.allocations.filter(retired=True).count(), 1)
        for name in ("confirm", "complete"):
            self.assertEqual(self.client.post(action, {"business_date": self.day, "action": name}).status_code, 302)
        detail = reverse("order_detail", args=[order.pk])
        self.assertContains(self.client.get(detail), "45,000 IQD")
        self.assertContains(self.client.get(detail), "Original gross profit")
        self.assertContains(self.client.get(detail), "Unpaid")
        allocation = line.allocations.get(retired=False)
        returned = self.client.post(reverse("order_return", args=[order.pk, allocation.pk]), {
            "business_date": self.day, "condition": "damaged", "quantity": 1, "reason": "Damaged", "posting_key": uuid4(),
        })
        self.assertRedirects(returned, detail)
        self.assertContains(self.client.get(detail), "Partially returned")
        payment = reverse("order_payment", args=[order.pk])
        self.assertContains(self.client.get(payment), "Record payment or refund")
        self.assertRedirects(self.client.post(payment, {
            "business_date": self.day, "direction": "payment", "amount": 22500, "method": "Cash", "posting_key": uuid4(),
        }), detail)

        category = ExpenseCategory.objects.create(name="Rent")
        response = self.client.post(reverse("expense_new"), {
            "reference": "EXP-1", "category": category.pk, "classification": "fixed",
            "amount": 200000, "business_date": self.day, "description": "Rent",
        })
        expense = Expense.objects.get()
        self.assertRedirects(response, reverse("expense_detail", args=[expense.pk]))
        self.assertEqual(self.client.post(reverse("expense_action", args=[expense.pk, "post"])).status_code, 302)
        self.assertEqual(self.client.post(reverse("expense_action", args=[expense.pk, "reverse"]), {
            "business_date": date(2025, 1, 3), "reason": "Duplicate operating charge",
        }).status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.reversal.business_date, date(2025, 1, 3))
