from decimal import Decimal
from uuid import uuid4

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalog.models import Variant
from apps.catalog.views import unit_cost
from apps.core.listing import cell, iqd, listing
from apps.finance.amounts import margin_percent, money, suggested_price
from apps.inventory.forms import VoidPurchaseForm
from apps.inventory.services import MICRO
from apps.inventory.views import quantity
from apps.production.forms import BatchCostForm, BatchForm, BatchMaterials, RecipeForm, SmartPriceForm
from apps.production.models import Batch, RecipeLine
from apps.production.services import complete_batch, void_batch
from apps.reports.periods import business_today

TABS = (
    ("Production batches", "batches"), ("Product recipes", "recipes"),
    ("Cost calculator", "cost_calculator"), ("Smart pricing", "smart_pricing"),
)


def tabs():
    return [(label, reverse(name)) for label, name in TABS]


def display(amount):
    return iqd(int(money(amount) * 100))


def batches(request):
    objects = Batch.objects.select_related("variant__product").order_by("-business_date", "-pk")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        objects = objects.filter(Q(code__icontains=q) | Q(variant__sku__icontains=q))
    if status in Batch.Status.values:
        objects = objects.filter(status=status)
    return listing(
        request, section="production", title="Production batches", objects=objects, tabs=tabs(),
        headings=("Batch", "Product", "Variant", "Date", "Sellable", "Defective", "Actual cost", "Status"),
        row=lambda b: (
            cell(b.code, reverse("batch_detail", args=[b.pk])), cell(b.variant.product.name),
            cell(b.variant.sku), cell(b.business_date.isoformat()), cell(b.sellable_units, numeric=True),
            cell(b.defective_units, numeric=True),
            cell(iqd(b.total_cost_minor) if b.status != Batch.Status.DRAFT else iqd(None), numeric=True),
            cell(b.get_status_display()),
        ),
        actions=(("New production batch", reverse("batch_new")),),
        filters=(
            ("q", "Batch or variant SKU", q, None),
            ("status", "Status", status, [("", "All statuses")] + list(Batch.Status.choices)),
        ),
    )


@transaction.atomic
def batch_form(request, pk=None):
    batch = get_object_or_404(Batch, pk=pk) if pk else Batch()
    if pk and batch.status != Batch.Status.DRAFT:
        return redirect("batch_detail", pk=pk)
    data = request.POST if request.method == "POST" else None
    initial = {} if pk else {"code": f"B-{business_today():%Y%m%d}-{uuid4().hex[:8].upper()}"}
    form = BatchForm(data, instance=batch, initial=initial)
    lines = BatchMaterials(data, instance=batch, prefix="lines")
    if request.method == "POST" and form.is_valid() and lines.is_valid():
        batch = form.save()
        lines.instance = batch
        lines.save()
        messages.success(request, "Production draft saved.")
        return redirect("batch_detail", pk=batch.pk)
    return render(request, "core/record_form.html", {
        "form": form, "lines": lines, "title": "Edit production batch" if pk else "New production batch",
        "section": "production", "back": reverse("batch_detail", args=[pk]) if pk else reverse("batches"),
        "submit": "Save draft", "line_heading": "Actual material consumption", "add_line_label": "Add material",
        "form_note": "Enter actual material usage in each material’s base unit. Enter printing or packaging charges only for separate external services.",
    })


def estimate_rows(variant, produced):
    result = []
    for line in variant.recipe.select_related("material").order_by("material__sku"):
        material = line.material
        required = line.microunits_per_item * produced
        cost = (
            Decimal(material.value_minor) * required / material.stock_microunits / 100
            if material.stock_microunits else None
        )
        result.append((
            material, quantity(required, material.base_unit), quantity(material.stock_microunits, material.base_unit),
            display(cost) if cost is not None else "—", required > material.stock_microunits,
        ))
    return result


def batch_detail(request, pk, *, void_form=None):
    batch = get_object_or_404(Batch.objects.select_related("variant__product"), pk=pk)
    lines = [
        (line, quantity(line.used_microunits, line.material.base_unit), iqd(line.cost_minor),
         quantity(line.planned_microunits, line.material.base_unit) if line.cost_minor is not None else "—")
        for line in batch.materials.select_related("material").order_by("pk")
    ]
    components = {
        "materials": 0, "printing": batch.printing_minor, "packaging": batch.packaging_minor,
        "labor": batch.labor_minor, "other": batch.other_minor,
    }
    for line, _, _, _ in lines:
        if line.cost_minor is not None:
            components[line.component] += line.cost_minor
    return render(request, "production/detail.html", {
        "batch": batch, "section": "production", "lines": lines, "components": [
            (name.title(), iqd(value)) for name, value in components.items()
        ],
        "cost": iqd(batch.total_cost_minor), "per_unit": unit_cost(batch.total_cost_minor, batch.sellable_units),
        "waste": margin_percent(Decimal(batch.defective_units), Decimal(batch.produced_units)),
        "estimate": estimate_rows(batch.variant, batch.planned_units) if batch.status == Batch.Status.DRAFT else (),
        "orders": batch.allocations.filter(retired=False, line__retired=False).select_related("line__order")
        .exclude(line__order__status__in=("pending", "cancelled")).order_by("-pk")[:10],
        "void_form": void_form if void_form is not None else VoidPurchaseForm(initial={"business_date": business_today()}),
    })


@require_POST
def batch_action(request, pk, action):
    batch = get_object_or_404(Batch, pk=pk)
    if action == "void":
        form = VoidPurchaseForm(request.POST)
        if form.is_valid():
            try:
                void_batch(pk, actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Production batch voided.")
                return redirect("batch_detail", pk=pk)
        return batch_detail(request, pk, void_form=form)
    if action == "delete":
        with transaction.atomic():
            get_object_or_404(Batch, pk=pk, status=Batch.Status.DRAFT).delete()
        messages.success(request, "Production draft deleted.")
        return redirect("batches")
    if action != "complete":
        return HttpResponseBadRequest("Unknown production action.")
    try:
        complete_batch(batch.pk, actor=request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Production batch completed.")
    return redirect("batch_detail", pk=batch.pk)


def recipes(request):
    variants = Variant.objects.select_related("product").annotate(lines=Count("recipe")).order_by("sku")
    search = request.GET.get("q", "").strip()
    if search:
        variants = variants.filter(Q(sku__icontains=search) | Q(product__name__icontains=search))
    return listing(
        request, section="production", title="Product recipes", objects=variants, tabs=tabs(),
        headings=("Variant", "Product", "Material lines"),
        row=lambda v: (
            cell(v.sku, reverse("recipe_detail", args=[v.pk])), cell(v.product.name), cell(v.lines, numeric=True),
        ),
        filters=(("q", "Product or variant SKU", search, None),),
    )


def recipe_detail(request, variant_pk):
    variant = get_object_or_404(Variant.objects.select_related("product"), pk=variant_pk)
    lines = variant.recipe.select_related("material").order_by("material__sku")
    return render(request, "production/recipe.html", {
        "section": "production", "variant": variant,
        "lines": [(line, quantity(line.microunits_per_item, line.material.base_unit)) for line in lines],
    })


@transaction.atomic
def recipe_form(request, variant_pk, pk=None):
    variant = get_object_or_404(Variant, pk=variant_pk)
    instance = get_object_or_404(RecipeLine, variant=variant, pk=pk) if pk else None
    form = RecipeForm(request.POST if request.method == "POST" else None, variant=variant, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Recipe line saved.")
        return redirect("recipe_detail", variant_pk=variant_pk)
    return render(request, "core/record_form.html", {
        "form": form, "section": "production", "title": "Edit recipe line" if pk else "Add recipe material",
        "back": reverse("recipe_detail", args=[variant_pk]),
    })


@require_POST
def recipe_remove(request, variant_pk, pk):
    get_object_or_404(RecipeLine, variant_id=variant_pk, pk=pk).delete()
    messages.success(request, "Recipe material removed.")
    return redirect("recipe_detail", variant_pk=variant_pk)


def calculator(request, form, title, result=()):
    return render(request, "production/calculator.html", {
        "form": form, "section": "production", "title": title, "result": result, "tabs": tabs(),
    })


def cost_calculator(request):
    form = BatchCostForm(request.POST if request.method == "POST" else None)
    result = ()
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data
        sellable = values["produced"] - values["defective"]
        total = ((values["materials"] + values["printing"] + values["packaging"]) * values["produced"]
                 + values["labor"] + values["other"])
        revenue = sellable * values["price"]
        margin = margin_percent(revenue - total, revenue)
        result = (
            ("Estimated batch cost", display(total)), ("Sellable units", sellable),
            ("Cost per sellable unit", display(total / sellable) if sellable else "No sellable units"),
            ("Potential batch gross profit", display(revenue - total)),
            ("Gross margin", f"{margin}%" if margin is not None else "N/A"),
        )
    return calculator(request, form, "Cost calculator", result)


def smart_pricing(request):
    form = SmartPriceForm(request.POST if request.method == "POST" else None)
    result = ()
    if request.method == "POST" and form.is_valid():
        values = form.cleaned_data
        cost = values["unit_cost"]
        batch = values["batch"]
        price = suggested_price(cost, values["margin"])
        profit = price - cost
        current = (batch.variant.override_price_minor if batch.variant.override_price_minor is not None
                   else batch.variant.product.default_price_minor) if batch else None
        result = (
            ("Cost basis", batch.code if batch else "Manual"), ("Unit cost", display(cost)),
            ("Suggested selling price", display(price)), ("Unit gross profit", display(profit)),
            ("Gross margin", f"{margin_percent(profit, price)}%"),
            ("Markup", f"{money(profit / cost * 100)}%"),
            ("Current default price", iqd(current)),
        )
    return calculator(request, form, "Smart pricing", result)
