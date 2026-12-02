from django.urls import path

from apps.sales import documents, views

urlpatterns = [
    path("", views.orders, name="orders"),
    path("new/", views.order_form, name="order_new"),
    path("customers/", views.customers, name="customers"),
    path("returns/", views.returns_list, name="returns_list"),
    path("invoices/", views.invoices_list, name="invoices_list"),
    path("customers/new/", views.customer_form, name="customer_new"),
    path("customers/<int:pk>/edit/", views.customer_form, name="customer_edit"),
    path("<int:pk>/", views.order_detail, name="order_detail"),
    path("<int:pk>/edit/", views.order_form, name="order_edit"),
    path("<int:pk>/action/", views.order_action, name="order_action"),
    path("<int:pk>/lines/new/", views.line_form, name="order_line_new"),
    path("<int:pk>/lines/<int:line_pk>/replace/", views.line_form, name="order_line_replace"),
    path("<int:pk>/lines/<int:line_pk>/remove/", views.remove_line, name="order_line_remove"),
    path("<int:pk>/lines/<int:line_pk>/allocate/", views.allocation_form, name="allocation_form"),
    path("<int:pk>/allocations/<int:allocation_pk>/remove/", views.remove_allocation, name="allocation_remove"),
    path("<int:pk>/allocations/<int:allocation_pk>/return/", views.return_form, name="order_return"),
    path("<int:pk>/payments/new/", views.payment_form, name="order_payment"),
    path("<int:pk>/invoice/<str:kind>/", documents.invoice_document, name="invoice_document"),
    path("returns/<int:pk>/credit-note/<str:kind>/", documents.credit_document, name="credit_document"),
]
