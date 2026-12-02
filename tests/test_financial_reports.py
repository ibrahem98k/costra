from datetime import date
from io import BytesIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from apps.catalog.models import Category, Product, Variant
from apps.finance.models import Expense, ExpenseCategory
from apps.finance.services import post_expense, reverse_expense
from apps.production.models import Batch
from apps.production.services import complete_batch
from apps.reports.financials import period_totals
from apps.reports.exports import REPORTS
from apps.reports.periods import Period
from apps.sales.models import Allocation, Order, OrderLine
from apps.sales.services import complete_order, confirm_order
from apps.sales.settlement import post_return


class FinancialReportTests(TestCase):
    day = date(2025, 7, 1)
    tomorrow = date(2025, 7, 2)

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("analyst")
        category = Category.objects.create(name="Hoodies")
        product = Product.objects.create(category=category, name="Standard hoodie", sku="HOOD",
                                         garment_type="Hoodie", default_price_minor=2_500_000)
        variant = Variant.objects.create(product=product, sku="HOOD-M")
        batch = Batch.objects.create(
            code="REFERENCE", variant=variant, business_date=cls.day, planned_units=100,
            produced_units=100, sellable_units=100, labor_minor=150_000_000,
        )
        cls.batch = complete_batch(batch.pk, actor=cls.user)
        order = Order.objects.create(number="REF-ORDER", business_date=cls.day)
        line = OrderLine.objects.create(order=order, variant=variant, quantity=60, price_minor=2_500_000)
        cls.allocation = Allocation.objects.create(line=line, batch=batch, quantity=60)
        confirm_order(order.pk, actor=cls.user, business_date=cls.day)
        cls.order = complete_order(order.pk, actor=cls.user, business_date=cls.day)
        category = ExpenseCategory.objects.create(name="Rent")
        expense = Expense.objects.create(
            reference="REF-EXPENSE", category=category, classification="fixed", amount_minor=20_000_000,
            business_date=cls.day, description="Facility expense",
        )
        cls.expense = post_expense(expense.pk, actor=cls.user)

    def test_reference_profit_and_remaining_stock_match_dashboard_and_analysis(self):
        totals = period_totals(Period(self.day, self.day))
        self.assertEqual(
            (totals.revenue, totals.cogs, totals.gross_profit, totals.expenses, totals.operating_profit),
            (150_000_000, 90_000_000, 60_000_000, 20_000_000, 40_000_000),
        )
        self.assertEqual((str(totals.gross_margin), str(totals.operating_margin)), ("40.00", "26.67"))
        self.batch.refresh_from_db()
        self.assertEqual((self.batch.on_hand, self.batch.stock_value_minor), (40, 60_000_000))
        self.client.force_login(self.user)
        query = {"preset": "custom", "start": self.day, "end": self.day}
        for route in ("workspace", "profit_analysis"):
            response = self.client.get(reverse(route), query)
            for figure in ("1,500,000 IQD", "900,000 IQD", "600,000 IQD", "200,000 IQD", "400,000 IQD", "26.67%"):
                self.assertContains(response, figure)

    def test_returns_and_reversals_belong_to_their_effective_dates(self):
        post_return(self.order.pk, actor=self.user, business_date=self.tomorrow, reason="Damaged",
                    allocation_id=self.allocation.pk, quantity=1, condition="damaged", posting_key=uuid4())
        reverse_expense(self.expense.pk, actor=self.user, business_date=self.tomorrow, reason="Duplicate")
        totals = period_totals(Period(self.tomorrow, self.tomorrow))
        self.assertEqual((totals.revenue, totals.cogs, totals.return_loss, totals.expenses),
                         (-2_500_000, -1_500_000, 1_500_000, -20_000_000))
        self.assertIsNone(totals.gross_margin)
        self.assertEqual(totals.operating_profit, 17_500_000)
        self.assertEqual(period_totals(Period(self.day, self.day)).operating_profit, 40_000_000)

    def test_calculations_and_bad_custom_period(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.post(reverse("break_even"), {
            "price": "25000", "unit_cost": "15000", "fixed_cost": "500000",
        }), "1,250,000 IQD")
        self.assertContains(self.client.post(reverse("what_if"), {
            "price": "25000", "cost": "15000", "units": 100, "fixed": "300000", "variable": "0",
            "change": 10, "new_price": "25000", "new_units": 100,
        }), "550,000 IQD")
        self.assertContains(self.client.get(reverse("workspace"), {
            "preset": "custom", "start": self.tomorrow, "end": self.day,
        }), "Enter an inclusive date range")
        self.assertEqual(Order.objects.count(), 1)

    def test_sales_analysis_and_expense_screen_share_effective_period(self):
        self.client.force_login(self.user)
        query = {"preset": "custom", "start": self.day, "end": self.day}
        sales = self.client.get(reverse("sales_analysis"), query)
        self.assertContains(sales, "Current outstanding on orders completed in this period")
        self.assertContains(sales, "1,500,000 IQD")
        self.assertContains(sales, "Best sellers by net units")
        self.assertContains(sales, "Hoodies")
        reverse_expense(self.expense.pk, actor=self.user, business_date=self.tomorrow, reason="Correction")
        result = self.client.get(reverse("expenses"), {**query, "start": self.tomorrow, "end": self.tomorrow})
        self.assertContains(result, "REF-EXPENSE")
        self.assertContains(result, "-200,000 IQD")

    def test_break_even_ceiling_and_zero_contribution(self):
        self.client.force_login(self.user)
        url = reverse("break_even")
        self.assertContains(self.client.post(url, {"price": 10, "unit_cost": 7, "fixed_cost": 4}), "20 IQD")
        self.assertContains(self.client.post(url, {"price": 10, "unit_cost": 10, "fixed_cost": 0}),
                            "Revenue equals total costs at every volume.")
        self.assertContains(self.client.post(url, {"price": 10, "unit_cost": 11, "fixed_cost": 1}),
                            "No positive sales volume")

    def test_comparison_requires_two_to_four_and_preserves_zero_activity_rows(self):
        self.client.force_login(self.user)
        first = self.batch.variant.product
        second = Product.objects.create(
            category=first.category, sku="UNSOLD", name="Unsold garment",
            garment_type="Hoodie", default_price_minor=2_500_000,
        )
        url = reverse("compare_products")
        params = {"preset": "custom", "start": self.day, "end": self.day}
        self.assertContains(self.client.get(url, {**params, "products": [first.pk]}),
                            "Select two to four products.")
        comparison = self.client.get(url, {**params, "products": [first.pk, second.pk]})
        for value in ("1,500,000 IQD", "600,000 IQD", "Unsold garment", "N/A"):
            self.assertContains(comparison, value)

    def test_exports_match_reference_and_require_login(self):
        query = {"preset": "custom", "start": self.day, "end": self.day}
        url = reverse("report_file", args=["profit-loss", "xlsx"])
        self.assertEqual(self.client.get(url, query).status_code, 302)
        self.client.force_login(self.user)
        response = self.client.get(url, query)
        result = load_workbook(BytesIO(b"".join(response.streaming_content)), read_only=True)
        rows = {row[0]: row[1] for row in result.active.values}
        self.assertEqual(rows["Operating profit"], 400_000)
        self.assertEqual(rows["COGS"], 900_000)
        self.assertEqual(rows["Operating margin"], "26.67%")
        result.close()
        for key in REPORTS:
            with self.subTest(report=key):
                pdf = self.client.get(reverse("report_file", args=[key, "pdf"]), query)
                self.assertEqual(pdf.status_code, 200)
                self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF-"))
                preview = self.client.get(reverse("report_file", args=[key, "print"]), query)
                self.assertContains(preview, "Download XLSX")

    def test_invoice_credit_and_spreadsheet_text_injection(self):
        self.client.force_login(self.user)
        invoice = reverse("invoice_document", args=[self.order.pk, "print"])
        self.assertContains(self.client.get(invoice), "1,500,000 IQD")
        self.assertNotContains(self.client.get(invoice), "COGS")
        returned = post_return(self.order.pk, actor=self.user, business_date=self.tomorrow, reason="Unworn return",
                               allocation_id=self.allocation.pk, quantity=1, condition="restockable", posting_key=uuid4())
        pdf = self.client.get(reverse("credit_document", args=[returned.pk, "pdf"]))
        self.assertTrue(b"".join(pdf.streaming_content).startswith(b"%PDF-"))
        self.expense.description = "=1+1"
        self.expense.save(update_fields=["description"])
        response = self.client.get(reverse("report_file", args=["expenses", "xlsx"]), {
            "preset": "custom", "start": self.day, "end": self.tomorrow,
        })
        workbook = load_workbook(BytesIO(b"".join(response.streaming_content)), read_only=True)
        cell = next(cell for row in workbook.active for cell in row if cell.value == "=1+1")
        self.assertEqual(cell.data_type, "s")
        workbook.close()
