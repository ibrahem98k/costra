from django.urls import path

from apps.catalog import views

urlpatterns = [
    path("", views.products, name="products"),
    path("new/", views.product_form, name="product_new"),
    path("categories/", views.categories, name="categories"),
    path("categories/new/", views.category_form, name="category_new"),
    path("categories/<int:pk>/edit/", views.category_form, name="category_edit"),
    path("<int:pk>/", views.product_detail, name="product_detail"),
    path("<int:pk>/edit/", views.product_form, name="product_edit"),
    path("<int:pk>/image/", views.product_image, name="product_image"),
    path("<int:product_pk>/variants/new/", views.variant_form, name="variant_new"),
    path("<int:product_pk>/variants/<int:pk>/edit/", views.variant_form, name="variant_edit"),
]
