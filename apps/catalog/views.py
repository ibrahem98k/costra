from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.db import transaction
from django.db.models import F, OuterRef, Q, Subquery, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_safe

from apps.catalog.forms import CategoryForm, ProductForm, VariantForm
from apps.catalog.models import Category, Product, Variant
from apps.core.listing import cell, iqd, listing
from apps.core.images import raster_response
from apps.inventory.services import sync_variant_alert
from apps.production.models import Batch
from apps.reports.financials import product_totals
from apps.reports.views import get_period, percent

FALLBACK = "/static/costra/garment.svg"


def products(request):
    latest = Batch.objects.filter(
        variant__product=OuterRef("pk"), status=Batch.Status.COMPLETED, sellable_units__gt=0,
    ).order_by("-business_date", "-pk")
    objects = Product.objects.select_related("category").annotate(available=Sum(
        F("variants__batches__on_hand") - F("variants__batches__reserved"),
        filter=Q(variants__batches__status=Batch.Status.COMPLETED), default=0,
    ), recent_batch_cost=Subquery(latest.values("total_cost_minor")[:1]),
        recent_batch_units=Subquery(latest.values("sellable_units")[:1]))
    search = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")
    sort = request.GET.get("sort", "")
    if search:
        objects = objects.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    if category.isdecimal() and len(category) < 18:
        objects = objects.filter(category_id=int(category))
    if status in ("active", "archived"):
        objects = objects.filter(active=status == "active")
    objects = objects.order_by({"sku": "sku", "price": "default_price_minor", "stock": "-available"}.get(sort, "name"), "id")
    categories = [("", "All categories")] + [(str(obj.pk), obj.name) for obj in Category.objects.order_by("name")]

    def row(product):
        detail = reverse("product_detail", args=[product.pk])
        image = reverse("product_image", args=[product.pk]) if product.image else FALLBACK
        return (
            cell(product.name, detail, image=image), cell(product.sku), cell(product.category.name),
            cell(iqd(product.default_price_minor), numeric=True), cell(product.available, numeric=True),
            cell(unit_cost(product.recent_batch_cost, product.recent_batch_units), numeric=True),
            cell("Active" if product.active else "Archived"), cell("Edit", reverse("product_edit", args=[product.pk])),
        )

    return listing(
        request, title="Products", section="products", objects=objects, row=row,
        headings=("Product", "SKU", "Category", "Default price", "Available", "Latest batch unit cost", "Status", "Actions"),
        actions=(("New product", reverse("product_new")), ("Categories", reverse("categories"))),
        filters=(
            ("q", "Product name or SKU", search, None), ("category", "Category", category, categories),
            ("status", "Status", status, (("", "All statuses"), ("active", "Active"), ("archived", "Archived"))),
            ("sort", "Sort by", sort, (("", "Name"), ("sku", "SKU"), ("price", "Price"), ("stock", "Available"))),
        ),
    )


def unit_cost(total, units):
    if not units:
        return iqd(None)
    return iqd(int((Decimal(total) / units).to_integral_value(rounding=ROUND_HALF_UP)))


def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related("category"), pk=pk)
    variants = Variant.objects.filter(product=product).annotate(available=Sum(
        F("batches__on_hand") - F("batches__reserved"),
        filter=Q(batches__status=Batch.Status.COMPLETED), default=0,
    )).order_by("sku")
    batches = Batch.objects.filter(variant__product=product).select_related("variant").order_by("-business_date", "-pk")
    latest = batches.filter(status=Batch.Status.COMPLETED, sellable_units__gt=0).first()
    period_form, period = get_period(request)
    metrics = ()
    if period:
        performance = product_totals(period, products=[product])[product]
        metrics = (
            ("Net units sold", performance.units), ("Net revenue", iqd(performance.revenue)),
            ("Historical COGS", iqd(performance.cogs)), ("Gross profit", iqd(performance.gross_profit)),
            ("Gross margin", percent(performance.gross_margin)),
        )
    return render(request, "catalog/detail.html", {
        "product": product, "section": "products", "price": iqd(product.default_price_minor),
        "image": reverse("product_image", args=[pk]) if product.image else FALLBACK,
        "variants": [
            (v, iqd(v.override_price_minor if v.override_price_minor is not None else product.default_price_minor))
            for v in variants
        ],
        "latest": latest,
        "unit_cost": unit_cost(latest.total_cost_minor, latest.sellable_units) if latest else None,
        "batch_history": batches.exclude(status=Batch.Status.DRAFT)[:10],
        "period_form": period_form, "period": period, "metrics": metrics,
    })


@require_safe
def product_image(request, pk):
    return raster_response(get_object_or_404(Product, pk=pk).image)


@transaction.atomic
def product_form(request, pk=None):
    product = get_object_or_404(Product, pk=pk) if pk else None
    form = ProductForm(
        request.POST if request.method == "POST" else None, request.FILES or None, instance=product,
    )
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        for variant in saved.variants.select_related("product"):
            sync_variant_alert(variant)
        messages.success(request, "Product saved.")
        return redirect("product_detail", pk=saved.pk)
    return render(request, "core/record_form.html", {
        "form": form, "section": "products", "title": "Edit product" if pk else "New product",
        "back": reverse("product_detail", args=[pk]) if pk else reverse("products"),
    })


def categories(request):
    return listing(
        request, title="Categories", section="products", objects=Category.objects.order_by("name"),
        headings=("Name", "Status", "Actions"),
        row=lambda obj: (cell(obj.name), cell("Active" if obj.active else "Archived"),
                         cell("Edit", reverse("category_edit", args=[obj.pk]))),
        actions=(("New category", reverse("category_new")), ("Products", reverse("products"))),
    )


def category_form(request, pk=None):
    instance = get_object_or_404(Category, pk=pk) if pk else None
    form = CategoryForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Category saved.")
        return redirect("categories")
    return render(request, "core/record_form.html", {
        "form": form, "section": "products", "title": "Edit category" if pk else "New category",
        "back": reverse("categories"),
    })


@transaction.atomic
def variant_form(request, product_pk, pk=None):
    product = get_object_or_404(Product, pk=product_pk)
    variant = get_object_or_404(Variant, product=product, pk=pk) if pk else None
    form = VariantForm(request.POST if request.method == "POST" else None, product=product, instance=variant)
    if request.method == "POST" and form.is_valid():
        sync_variant_alert(form.save())
        messages.success(request, "Variant saved.")
        return redirect("product_detail", pk=product.pk)
    return render(request, "core/record_form.html", {
        "form": form, "section": "products", "title": "Edit variant" if pk else "New variant",
        "back": reverse("product_detail", args=[product.pk]),
    })
