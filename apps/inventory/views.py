from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q, Sum
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalog.models import Variant
from apps.core.listing import cell, iqd, listing
from apps.inventory.forms import MaterialForm, PurchaseForm, PurchaseLines, SupplierForm, VoidPurchaseForm
from apps.inventory.models import Material, Purchase, RawMovement, Supplier
from apps.inventory.services import MICRO, post_purchase, sync_material_alert, void_purchase
from apps.production.models import Batch, FinishedMovement
from apps.reports.periods import business_today

VIEWS = (
    ("Raw materials", "materials"), ("Finished products", "finished_stock"),
    ("Purchases", "purchases"), ("Suppliers", "suppliers"), ("Stock movements", "stock_movements"),
    ("Low stock", "low_stock"),
)


def inventory_list(request, **kwargs):
    return listing(request, section="inventory", tabs=[(label, reverse(name)) for label, name in VIEWS], **kwargs)


def quantity(raw, unit):
    return f"{format((Decimal(raw) / MICRO).normalize(), 'f')} {unit}"


def stock_row(obj):
    average = (
        (Decimal(obj.value_minor) * MICRO / obj.stock_microunits).to_integral_value(rounding=ROUND_HALF_UP)
        if obj.stock_microunits else None
    )
    return (
        cell(obj.name, reverse("material_edit", args=[obj.pk])), cell(obj.sku), cell(obj.category),
        cell(quantity(obj.stock_microunits, obj.base_unit), numeric=True),
        cell(quantity(obj.reorder_microunits, obj.base_unit), numeric=True),
        cell(iqd(int(average)) if average is not None else iqd(None), numeric=True),
        cell(iqd(obj.value_minor), numeric=True), cell("Active" if obj.active else "Archived"),
    )


MATERIAL_HEADINGS = ("Material", "SKU", "Category", "On hand", "Threshold", "Average cost / base unit", "Value", "Status")


def materials(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    objects = Material.objects.order_by("name", "pk")
    if q:
        objects = objects.filter(Q(name__icontains=q) | Q(sku__icontains=q))
    if status in ("active", "archived"):
        objects = objects.filter(active=status == "active")
    return inventory_list(
        request, title="Raw materials", objects=objects, row=stock_row, headings=MATERIAL_HEADINGS,
        actions=(("New material", reverse("material_new")),), filters=(
            ("q", "Material name or SKU", q, None),
            ("status", "Status", status, (("", "All statuses"), ("active", "Active"), ("archived", "Archived"))),
        ),
    )


@transaction.atomic
def material_form(request, pk=None):
    instance = get_object_or_404(Material, pk=pk) if pk else None
    form = MaterialForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        sync_material_alert(form.save())
        messages.success(request, "Material saved.")
        return redirect("materials")
    return record(request, form, "Edit material" if pk else "New material", "materials")


def suppliers(request):
    objects = Supplier.objects.order_by("name")
    if q := request.GET.get("q", "").strip():
        objects = objects.filter(name__icontains=q)
    return inventory_list(
        request, title="Suppliers", objects=objects, headings=("Supplier", "Contact", "Status", "Purchases"),
        row=lambda obj: (cell(obj.name, reverse("supplier_edit", args=[obj.pk])), cell(obj.contact or "—"),
                         cell(obj.active and "Active" or "Archived"),
                         cell("View purchases", f"{reverse('purchases')}?supplier={obj.pk}")),
        actions=(("New supplier", reverse("supplier_new")),), filters=(("q", "Supplier name", q, None),),
    )


def supplier_form(request, pk=None):
    instance = get_object_or_404(Supplier, pk=pk) if pk else None
    form = SupplierForm(request.POST if request.method == "POST" else None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Supplier saved.")
        return redirect("suppliers")
    return record(request, form, "Edit supplier" if pk else "New supplier", "suppliers")


def purchases(request):
    objects = Purchase.objects.select_related("supplier").annotate(total=Sum("lines__cost_minor")).order_by("-business_date", "-pk")
    supplier = request.GET.get("supplier", "")
    status = request.GET.get("status", "")
    search = request.GET.get("q", "").strip()
    if supplier.isdecimal() and len(supplier) < 18:
        objects = objects.filter(supplier_id=int(supplier))
    if status in Purchase.Status.values:
        objects = objects.filter(status=status)
    if search:
        objects = objects.filter(reference__icontains=search)
    return inventory_list(
        request, title="Purchases", objects=objects, headings=("Reference", "Supplier", "Date", "Status", "Posted value"),
        row=lambda obj: (cell(obj.reference, reverse("purchase_detail", args=[obj.pk])), cell(obj.supplier.name),
                         cell(obj.business_date.isoformat()), cell(obj.get_status_display()), cell(iqd(obj.total), numeric=True)),
        actions=(("New purchase", reverse("purchase_new")),), filters=(
            ("q", "Purchase reference", search, None),
            ("supplier", "Supplier", supplier, [("", "All suppliers")] + [(str(s.pk), s.name) for s in Supplier.objects.order_by("name")]),
            ("status", "Status", status, [("", "All statuses")] + list(Purchase.Status.choices)),
        ),
    )


def record(request, form, title, back):
    return render(request, "core/record_form.html", {
        "form": form, "title": title, "section": "inventory", "back": reverse(back),
    })


@transaction.atomic
def purchase_form(request, pk=None):
    instance = get_object_or_404(Purchase, pk=pk) if pk else Purchase()
    if pk and instance.status != Purchase.Status.DRAFT:
        return redirect("purchase_detail", pk=pk)
    data = request.POST if request.method == "POST" else None
    form = PurchaseForm(data, instance=instance)
    lines = PurchaseLines(data, instance=instance, prefix="lines")
    if request.method == "POST" and form.is_valid() and lines.is_valid():
        purchase = form.save()
        lines.instance = purchase
        lines.save()
        messages.success(request, "Purchase draft saved.")
        return redirect("purchase_detail", pk=purchase.pk)
    return render(request, "core/record_form.html", {
        "form": form, "lines": lines, "title": "Edit purchase" if pk else "New purchase",
        "section": "inventory", "back": reverse("purchase_detail", args=[pk]) if pk else reverse("purchases"),
        "submit": "Save draft",
    })


def purchase_detail(request, pk, *, void_form=None):
    purchase = get_object_or_404(Purchase.objects.select_related("supplier"), pk=pk)
    lines = [(line, iqd(line.cost_minor)) for line in purchase.lines.select_related("material").order_by("pk")]
    total = iqd(sum(line.cost_minor for line, _ in lines)) if purchase.status != Purchase.Status.DRAFT else None
    return render(request, "inventory/purchase.html", {
        "purchase": purchase, "lines": lines, "total": total, "section": "inventory",
        "void_form": void_form if void_form is not None else VoidPurchaseForm(initial={"business_date": business_today()}),
    })


@require_POST
def purchase_action(request, pk, action):
    purchase = get_object_or_404(Purchase, pk=pk)
    if action == "void":
        form = VoidPurchaseForm(request.POST)
        if form.is_valid():
            try:
                void_purchase(pk, actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Purchase reversed.")
                return redirect("purchase_detail", pk=pk)
        return purchase_detail(request, pk, void_form=form)
    if action == "delete":
        with transaction.atomic():
            draft = get_object_or_404(Purchase, pk=pk, status=Purchase.Status.DRAFT)
            draft.delete()
        messages.success(request, "Purchase draft deleted.")
        return redirect("purchases")
    if action != "post":
        return HttpResponseBadRequest("Unknown purchase action.")
    try:
        post_purchase(purchase.pk, actor=request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, "Purchase posted to stock.")
    return redirect("purchase_detail", pk=pk)


def finished_stock(request):
    objects = Batch.objects.filter(status=Batch.Status.COMPLETED).select_related("variant__product").order_by("-business_date", "-pk")
    return inventory_list(
        request, title="Finished products", objects=objects,
        headings=("Batch", "Product", "Variant", "Date", "On hand", "Reserved", "Available", "Unit cost", "Stock value"),
        row=lambda b: (
            cell(b.code, reverse("batch_detail", args=[b.pk])),
            cell(b.variant.product.name, reverse("product_detail", args=[b.variant.product_id])),
            cell(b.variant.sku), cell(b.business_date.isoformat()), cell(b.on_hand, numeric=True),
            cell(b.reserved, numeric=True), cell(b.on_hand - b.reserved, numeric=True),
            cell(iqd(int((Decimal(b.total_cost_minor) / b.sellable_units).to_integral_value(rounding=ROUND_HALF_UP)))
                 if b.sellable_units else iqd(None), numeric=True), cell(iqd(b.stock_value_minor), numeric=True),
        ),
    )


def stock_movements(request):
    kind = request.GET.get("kind", "")
    filters = (("kind", "Ledger", kind, (("", "Raw materials"), ("finished", "Finished products"))),)
    if kind == "finished":
        return inventory_list(
            request, title="Stock movements", objects=FinishedMovement.objects.select_related("batch").order_by("-business_date", "-pk"),
            headings=("Date", "Batch", "Movement", "Units", "Reservation", "On hand", "Value change", "Closing value"),
            row=lambda x: (
                cell(x.business_date.isoformat()), cell(x.batch.code, reverse("batch_detail", args=[x.batch_id])),
                cell(x.get_kind_display()),
                cell(x.units_delta, numeric=True), cell(x.reserved_delta, numeric=True),
                cell(x.on_hand_after, numeric=True), cell(iqd(x.value_delta_minor), numeric=True),
                cell(iqd(x.value_after_minor), numeric=True),
            ), filters=filters,
        )
    objects = RawMovement.objects.select_related("material", "purchase_line__purchase", "batch_material__batch").order_by("-business_date", "-pk")

    def row(x):
        source = x.purchase_line.purchase if x.purchase_line else x.batch_material.batch
        link = reverse("purchase_detail" if x.purchase_line else "batch_detail", args=[source.pk])
        code = source.reference if x.purchase_line else source.code
        label = "Reversal" if x.reversal_of_id else ("Receipt" if x.purchase_line_id else "Usage")
        return (
            cell(x.business_date.isoformat()), cell(x.material.sku), cell(label), cell(code, link),
            cell(quantity(x.quantity_delta, x.material.base_unit), numeric=True),
            cell(quantity(x.stock_after, x.material.base_unit), numeric=True),
            cell(iqd(x.value_delta_minor), numeric=True), cell(iqd(x.value_after_minor), numeric=True),
        )
    return inventory_list(
        request, title="Stock movements", objects=objects, row=row,
        headings=("Date", "Material", "Movement", "Reference", "Quantity", "On hand", "Value change", "Closing value"),
        filters=filters,
    )


def low_stock(request):
    kind = request.GET.get("kind", "")
    filters = (("kind", "Stock type", kind, (("", "Raw materials"), ("finished", "Finished products"))),)
    if kind == "finished":
        objects = Variant.objects.filter(active=True, product__active=True).select_related("product").annotate(
            available=Sum(F("batches__on_hand") - F("batches__reserved"),
                          filter=Q(batches__status=Batch.Status.COMPLETED), default=0),
        ).filter(available__lte=F("stock_threshold")).order_by("available", "sku")
        return inventory_list(
            request, title="Low stock", objects=objects, headings=("Product", "Variant", "Available", "Threshold"),
            row=lambda x: (cell(x.product.name, reverse("product_detail", args=[x.product_id])), cell(x.sku),
                           cell(x.available, numeric=True), cell(x.stock_threshold, numeric=True)), filters=filters,
        )
    return inventory_list(
        request, title="Low stock",
        objects=Material.objects.filter(active=True, stock_microunits__lte=F("reorder_microunits")).order_by("name"),
        row=stock_row, headings=MATERIAL_HEADINGS, filters=filters,
    )
