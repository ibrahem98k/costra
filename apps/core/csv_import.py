import csv
from io import StringIO
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalog.forms import ProductForm, VariantForm
from apps.catalog.models import Category, Product, Variant
from apps.inventory.models import Material
from apps.inventory.forms import MaterialForm
from apps.inventory.services import sync_material_alert, sync_variant_alert

SCHEMAS = {
    "products": ("name", "sku", "category", "garment_type", "default_price"),
    "variants": ("product_sku", "sku", "color", "size", "stock_threshold", "override_price"),
    "materials": ("name", "sku", "category", "base_unit", "cost_component", "reorder_quantity"),
}
SESSION_KEY = "costra_csv_preview"
MAX_BYTES = 256 * 1024
MAX_ROWS = 250


class UploadForm(forms.Form):
    kind = forms.ChoiceField(label="Record type", choices=[(key, key.title()) for key in SCHEMAS])
    upload = forms.FileField(label="CSV file", widget=forms.FileInput(attrs={"accept": ".csv,text/csv"}))


def read_rows(upload, kind):
    if upload.size > MAX_BYTES:
        raise ValueError("CSV files must be at most 256 KB.")
    try:
        reader = csv.reader(StringIO(upload.read().decode("utf-8-sig"), newline=""), strict=True)
        headers = SCHEMAS[kind]
        if tuple(next(reader, [])) != headers:
            raise ValueError("The header does not match the template for this record type.")
        rows = []
        for cells in reader:
            if not cells or all(not value.strip() for value in cells):
                continue
            if len(rows) >= MAX_ROWS:
                raise ValueError("Import at most 250 rows at a time.")
            if len(cells) != len(headers) or any(len(cell) > 500 for cell in cells):
                raise ValueError(f"Line {reader.line_num} has the wrong number of columns or a value longer than 500 characters.")
            rows.append((reader.line_num, dict(zip(headers, (value.strip() for value in cells)))))
    except (UnicodeError, csv.Error) as exc:
        raise ValueError("Upload a valid UTF-8 CSV file.") from exc
    if not rows:
        raise ValueError("The CSV file has no records.")
    return rows


def validate(kind, rows):
    result, forms_to_save = [], []
    seen_skus, seen_variants = set(), set()
    model = {"products": Product, "variants": Variant, "materials": Material}[kind]
    for line, values in rows:
        data = {**values, "active": "on"}
        errors = []
        form = None
        sku = values["sku"].casefold()
        if sku and sku in seen_skus:
            errors.append("This SKU occurs more than once in the file.")
        if sku and model.objects.filter(sku__iexact=values["sku"]).exists():
            errors.append("This SKU already exists.")
        seen_skus.add(sku)
        if kind == "products":
            categories = list(Category.objects.filter(active=True, name__iexact=values["category"])[:2])
            if len(categories) != 1:
                errors.append("Category must match one active category name.")
            else:
                form = ProductForm({**data, "category": categories[0].pk})
        elif kind == "variants":
            products = list(Product.objects.filter(active=True, sku__iexact=values["product_sku"])[:2])
            if len(products) != 1:
                errors.append("Product SKU must match exactly one active product.")
            else:
                product = products[0]
                combination = (product.pk, values["color"].casefold(), values["size"].casefold())
                if combination in seen_variants:
                    errors.append("This product, color and size occur more than once in the file.")
                seen_variants.add(combination)
                form = VariantForm(data, product=product)
        else:
            form = MaterialForm(data)
        if form is not None:
            if form.is_valid() and not errors:
                forms_to_save.append(form)
            else:
                errors.extend(f"{field}: {issue}" for field, issues in form.errors.items() for issue in issues)
        result.append((line, values["sku"], [(key.replace("_", " "), value) for key, value in values.items()
                                            if key != "sku"], errors))
    return result, forms_to_save


def import_csv(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        request.session.pop(SESSION_KEY, None)
    if request.method == "POST" and form.is_valid():
        kind = form.cleaned_data["kind"]
        try:
            rows = read_rows(form.cleaned_data["upload"], kind)
        except ValueError as exc:
            form.add_error("upload", str(exc))
        else:
            token = uuid4().hex
            request.session[SESSION_KEY] = {"kind": kind, "rows": rows, "token": token}
            preview, _ = validate(kind, rows)
            return render_preview(request, form, preview, token)
    return render_preview(request, form)


def render_preview(request, form, preview=None, token=""):
    return render(request, "core/csv_import.html", {
        "title": "CSV import", "section": "settings", "form": form, "preview": preview,
        "token": token, "can_confirm": preview and not any(errors for _, _, _, errors in preview),
        "templates": [(kind.title(), reverse("csv_template", args=[kind])) for kind in SCHEMAS],
    })


@require_POST
@transaction.atomic
def confirm_csv(request):
    preview = request.session.get(SESSION_KEY)
    if not preview or preview["token"] != request.POST.get("token"):
        messages.error(request, "This preview is no longer available. Upload the file again.")
        return redirect("import_csv")
    kind = preview["kind"]
    result, forms_to_save = validate(kind, preview["rows"])
    if any(errors for _, _, _, errors in result):
        return render_preview(request, UploadForm(), result, preview["token"])
    for form in forms_to_save:
        saved = form.save()
        if kind == "materials":
            sync_material_alert(saved)
        elif kind == "variants":
            sync_variant_alert(saved)
    del request.session[SESSION_KEY]
    messages.success(request, f"Imported {len(forms_to_save)} {kind}.")
    return redirect("import_csv")


def csv_template(request, kind):
    if kind not in SCHEMAS:
        raise Http404
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="costra-{kind}.csv"'
    csv.writer(response).writerow(SCHEMAS[kind])
    return response
