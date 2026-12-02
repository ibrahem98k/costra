from django.urls import path

from apps.production import views

urlpatterns = [
    path("", views.batches, name="batches"),
    path("new/", views.batch_form, name="batch_new"),
    path("recipes/", views.recipes, name="recipes"),
    path("recipes/<int:variant_pk>/", views.recipe_detail, name="recipe_detail"),
    path("recipes/<int:variant_pk>/new/", views.recipe_form, name="recipe_new"),
    path("recipes/<int:variant_pk>/<int:pk>/edit/", views.recipe_form, name="recipe_edit"),
    path("recipes/<int:variant_pk>/<int:pk>/remove/", views.recipe_remove, name="recipe_remove"),
    path("cost-calculator/", views.cost_calculator, name="cost_calculator"),
    path("smart-pricing/", views.smart_pricing, name="smart_pricing"),
    path("<int:pk>/", views.batch_detail, name="batch_detail"),
    path("<int:pk>/edit/", views.batch_form, name="batch_edit"),
    path("<int:pk>/action/<str:action>/", views.batch_action, name="batch_action"),
]
