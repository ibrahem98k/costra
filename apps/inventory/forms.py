from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from apps.inventory.models import Material, Purchase, PurchaseLine, Supplier
from apps.inventory.services import MICRO
from apps.inventory.units import to_base
from apps.reports.periods import business_today


class MaterialForm(forms.ModelForm):
    reorder_quantity = forms.DecimalField(label="Reorder threshold in base units", min_value=0, max_digits=15, decimal_places=6)

    class Meta:
        model = Material
        fields = ("name", "sku", "category", "cost_component", "garment_variant", "base_unit", "reorder_quantity", "active")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["reorder_quantity"] = Decimal(self.instance.reorder_microunits) / MICRO
        if self.instance.pk and self.instance.movements.exists():
            for field in ("base_unit", "garment_variant"):
                self.fields[field].disabled = True
            self.fields["base_unit"].help_text = "The unit is fixed after a stock movement."

    def clean(self):
        data = super().clean()
        if data.get("base_unit") == "piece" and "reorder_quantity" in data:
            quantity = data["reorder_quantity"]
            if quantity != quantity.to_integral_value():
                self.add_error("reorder_quantity", "Piece thresholds must be whole numbers.")
        if data.get("garment_variant") and data.get("base_unit") != "piece":
            self.add_error("base_unit", "Raw garments must be counted in pieces.")
        return data

    def save(self, commit=True):
        self.instance.reorder_microunits = int(self.cleaned_data["reorder_quantity"] * MICRO)
        if commit and self.instance.pk:
            self.instance.save(update_fields=[
                "name", "sku", "category", "cost_component", "garment_variant", "base_unit",
                "reorder_microunits", "active", "updated_at",
            ])
            return self.instance
        return super().save(commit)


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ("name", "contact", "notes", "active")
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}


class PurchaseForm(forms.ModelForm):
    class Meta:
        model = Purchase
        fields = ("reference", "supplier", "business_date", "notes")
        widgets = {
            "business_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial["business_date"] = business_today()
        self.fields["supplier"].queryset = Supplier.objects.filter(active=True).order_by("name")


class PurchaseLineForm(forms.ModelForm):
    input_quantity = forms.DecimalField(min_value=Decimal("0.000001"), max_digits=15, decimal_places=6)
    price_per_input_unit = forms.DecimalField(label="Price per input unit (IQD)", min_value=0, max_digits=15, decimal_places=6)

    class Meta:
        model = PurchaseLine
        fields = ("material", "input_quantity", "input_unit", "price_per_input_unit")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = Material.objects.filter(active=True).order_by("name")

    def clean(self):
        data = super().clean()
        if {"material", "input_quantity", "input_unit"} <= data.keys():
            try:
                canonical = to_base(data["input_quantity"], data["input_unit"], data["material"].base_unit) * MICRO
                if canonical != canonical.to_integral_value():
                    raise ValueError("Quantity exceeds the supported base-unit precision.")
            except ValueError as exc:
                self.add_error("input_quantity", str(exc))
        return data


PurchaseLines = inlineformset_factory(
    Purchase, PurchaseLine, form=PurchaseLineForm, extra=0, min_num=1, validate_min=True,
    max_num=50, validate_max=True, absolute_max=50,
)


class VoidPurchaseForm(forms.Form):
    business_date = forms.DateField(widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))
