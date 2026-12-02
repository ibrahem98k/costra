from datetime import date
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.db.models import F, Sum
from django.test import TestCase

from apps.catalog.models import Product, Variant
from apps.core.demo import seed
from apps.core.models import BusinessProfile
from apps.finance.models import Expense
from apps.inventory.models import Material, Purchase, RawMovement
from apps.production.models import Batch, BatchLoss
from apps.reports.financials import period_totals
from apps.reports.forms import month_period
from apps.sales.models import Customer, Order, Return


class DemoTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings_context = self.settings(MEDIA_ROOT=media.name)
        settings_context.enable()
        self.addCleanup(settings_context.disable)

    def test_repeat_and_reset_preserve_profile_and_reconcile_stock(self):
        reference = date(2025, 12, 1)
        local_user = get_user_model().objects.create_user("owner")
        profile = BusinessProfile.objects.create(pk=1, name="Preserved business")
        self.assertTrue(seed(reference))
        self.assertFalse(seed(reference))
        pictures = [product.image for product in Product.objects.all()]
        self.assertEqual(len({picture.name for picture in pictures}), 15)
        self.assertTrue(all(picture.storage.exists(picture.name) for picture in pictures))
        data = {model.__name__: model.objects.count() for model in
                (Product, Variant, Material, Purchase, Batch, Customer, Order, Expense, Return)}
        self.assertEqual(data, {
            "Product": 15, "Variant": 60, "Material": 35, "Purchase": 40, "Batch": 50,
            "Customer": 80, "Order": 300, "Expense": 60, "Return": 36,
        })
        self.assertEqual(BatchLoss.objects.count(), 2)
        self.assertFalse(Batch.objects.filter(reserved__gt=F("on_hand")).exists())
        self.assertTrue(Order.objects.filter(business_date=reference, status=Order.Status.COMPLETED).exists())
        for material in Material.objects.all():
            change = RawMovement.objects.filter(material=material).aggregate(
                quantity=Sum("quantity_delta"), value=Sum("value_delta_minor"),
            )
            self.assertEqual((material.stock_microunits, material.value_minor), (change["quantity"], change["value"]))
        self.assertLess(period_totals(month_period(date(2025, 4, 1))).operating_profit, 0)
        self.assertGreater(period_totals(month_period(reference)).revenue, 0)
        self.assertTrue(seed(reference, resetting=True))
        self.assertEqual(Order.objects.count(), 300)
        self.assertTrue(get_user_model().objects.filter(pk=local_user.pk).exists())
        profile.refresh_from_db()
        self.assertEqual(profile.name, "Preserved business")
