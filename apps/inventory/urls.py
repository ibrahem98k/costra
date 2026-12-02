from django.urls import path

from apps.inventory import views

urlpatterns = [
    path("", views.materials, name="materials"),
    path("materials/new/", views.material_form, name="material_new"),
    path("materials/<int:pk>/edit/", views.material_form, name="material_edit"),
    path("finished/", views.finished_stock, name="finished_stock"),
    path("movements/", views.stock_movements, name="stock_movements"),
    path("low-stock/", views.low_stock, name="low_stock"),
    path("suppliers/", views.suppliers, name="suppliers"),
    path("suppliers/new/", views.supplier_form, name="supplier_new"),
    path("suppliers/<int:pk>/edit/", views.supplier_form, name="supplier_edit"),
    path("purchases/", views.purchases, name="purchases"),
    path("purchases/new/", views.purchase_form, name="purchase_new"),
    path("purchases/<int:pk>/", views.purchase_detail, name="purchase_detail"),
    path("purchases/<int:pk>/edit/", views.purchase_form, name="purchase_edit"),
    path("purchases/<int:pk>/action/<str:action>/", views.purchase_action, name="purchase_action"),
]
