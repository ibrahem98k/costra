from django.urls import path

from apps.finance import views

urlpatterns = [
    path("", views.expenses, name="expenses"),
    path("new/", views.expense_form, name="expense_new"),
    path("categories/", views.categories, name="expense_categories"),
    path("categories/new/", views.category_form, name="expense_category_new"),
    path("categories/<int:pk>/edit/", views.category_form, name="expense_category_edit"),
    path("<int:pk>/", views.expense_detail, name="expense_detail"),
    path("<int:pk>/edit/", views.expense_form, name="expense_edit"),
    path("<int:pk>/action/<str:action>/", views.expense_action, name="expense_action"),
]
