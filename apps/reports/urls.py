from django.urls import path

from apps.reports import exports, views

urlpatterns = [
    path("", views.profit_analysis, name="profit_analysis"),
    path("sales/", views.sales_analysis, name="sales_analysis"),
    path("costs/", views.cost_breakdown, name="cost_breakdown"),
    path("products/", views.product_profitability, name="product_profitability"),
    path("compare/", views.compare_products, name="compare_products"),
    path("break-even/", views.break_even, name="break_even"),
    path("what-if/", views.what_if, name="what_if"),
    path("target/", views.edit_target, name="edit_target"),
    path("files/", exports.reports_index, name="reports_index"),
    path("files/<slug:key>/<str:kind>/", exports.report_file, name="report_file"),
]
