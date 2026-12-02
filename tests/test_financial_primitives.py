from decimal import Decimal
from unittest import TestCase

from apps.finance.amounts import issue_value, margin_percent, suggested_price
from apps.inventory.units import to_base


class FinancialPrimitiveTests(TestCase):
    def test_apparel_reference_values(self):
        cost = issue_value(Decimal("1500000"), Decimal("100"), Decimal("60"))
        self.assertEqual(cost, Decimal("900000"))
        self.assertEqual(Decimal("1500000") - cost, Decimal("600000"))
        self.assertEqual(margin_percent(Decimal("400000"), Decimal("1500000")), Decimal("26.67"))

    def test_last_issue_uses_the_remaining_value(self):
        first = issue_value(Decimal("100"), Decimal("3"), Decimal("1"))
        second = issue_value(Decimal("100") - first, Decimal("2"), Decimal("1"))
        last = issue_value(Decimal("100") - first - second, Decimal("1"), Decimal("1"))
        self.assertEqual((first, second, last), (Decimal("33.33"), Decimal("33.34"), Decimal("33.33")))

    def test_target_price(self):
        self.assertEqual(suggested_price(Decimal("15000"), Decimal("40")), Decimal("25000"))
        with self.assertRaises(ValueError):
            suggested_price(Decimal("15000"), Decimal("100"))

    def test_unit_conversion_and_validation(self):
        self.assertEqual(to_base(Decimal("1"), "kg", "g"), Decimal("1000"))
        self.assertEqual(issue_value(Decimal("10000"), Decimal("1000"), Decimal("200")), Decimal("2000"))
        with self.assertRaises(ValueError):
            to_base(Decimal("0.5"), "piece", "piece")
        with self.assertRaises(ValueError):
            to_base(Decimal("2"), "m", "g")
