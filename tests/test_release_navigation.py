from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ReleaseNavigationTests(TestCase):
    public_sections = (
        "workspace", "products", "categories", "materials", "finished_stock", "stock_movements",
        "low_stock", "purchases", "suppliers", "batches", "recipes", "cost_calculator", "smart_pricing",
        "orders", "customers", "returns_list", "invoices_list", "expenses", "expense_categories",
        "profit_analysis", "sales_analysis", "cost_breakdown", "product_profitability", "compare_products",
        "break_even", "what_if", "reports_index", "edit_target", "settings_home", "password_change",
        "activity", "onboarding", "import_csv", "backups", "global_search", "notifications",
    )

    def test_navigation_gates_and_empty_pages(self):
        for route in self.public_sections:
            with self.subTest(anonymous=route):
                self.assertRedirects(self.client.get(reverse(route)), f"/login/?next={reverse(route)}",
                                     fetch_redirect_response=False)
        self.client.force_login(get_user_model().objects.create_user("navigator"))
        for route in self.public_sections:
            with self.subTest(authenticated=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
