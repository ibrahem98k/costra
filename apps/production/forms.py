from decimal import Decimal

from django import forms
from django.forms import inlineformset_factory

from apps.catalog.models import Variant
from apps.inventory.models import Material
from apps.inventory.services import MICRO
from apps.production.models import Batch, BatchMaterial, RecipeLine
from apps.reports.periods import business_today


class CostInput(forms.DecimalField):
    def __init__(self, label, **kwargs):
        super().__init__(label=label, max_digits=13, decimal_places=2, min_value=0, **kwargs)


class BatchForm(forms.ModelForm):
    printing = CostInput("External printing service (IQD)", initial=0, required=False)
    packaging = CostInput("External packaging service (IQD)", initial=0, required=False)
    labor = CostInput("Direct labor (IQD)", initial=0, required=False)
    other = CostInput("Other direct charges (IQD)", initial=0, required=False)

    class Meta:
        model = Batch
        fields = (
            "code", "variant", "business_date", "planned_units", "produced_units", "defective_units",
            "printing", "packaging", "labor", "other", "notes",
        )
        labels = {"business_date": "Production date", "produced_units": "Actual units produced"}
        widgets = {
            "business_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {"defective_units": "Sellable units equal actual production less defective units."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["variant"].queryset = Variant.objects.filter(
            active=True, product__active=True, product__category__active=True,
        ).order_by("sku")
        if not self.instance.pk:
            self.initial["business_date"] = business_today()
        for name in ("printing", "packaging", "labor", "other"):
            self.initial[name] = Decimal(getattr(self.instance, f"{name}_minor")) / 100

    def clean(self):
        data = super().clean()
        if {"produced_units", "defective_units"} <= data.keys():
            actual = data["produced_units"]
            defective = data["defective_units"]
            if defective > actual:
                self.add_error("defective_units", "Defects cannot exceed actual production.")
            else:
                self.instance.sellable_units = actual - defective
        return data

    def save(self, commit=True):
        for name in ("printing", "packaging", "labor", "other"):
            setattr(self.instance, f"{name}_minor", int((self.cleaned_data[name] or 0) * 100))
        return super().save(commit)


class BatchMaterialForm(forms.ModelForm):
    quantity = forms.DecimalField(
        label="Actual quantity in material base units", max_digits=15, decimal_places=6,
        min_value=Decimal("0.000001"),
    )

    class Meta:
        model = BatchMaterial
        fields = ("material", "quantity")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["material"].queryset = Material.objects.filter(active=True).order_by("name")
        if self.instance.pk:
            self.initial["quantity"] = Decimal(self.instance.used_microunits) / MICRO

    def clean(self):
        data = super().clean()
        material, quantity = data.get("material"), data.get("quantity")
        if material and quantity is not None:
            if material.base_unit == "piece" and quantity != quantity.to_integral_value():
                self.add_error("quantity", "Piece quantities must be whole.")
            else:
                self.instance.used_microunits = int(quantity * MICRO)
        return data


class BatchMaterialsBase(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            data = form.cleaned_data
            material = data.get("material")
            if not material or data.get("DELETE"):
                continue
            if material.pk in seen:
                raise forms.ValidationError("Enter each material once.")
            seen.add(material.pk)
            if material.garment_variant_id and material.garment_variant_id != self.instance.variant_id:
                form.add_error("material", "This raw garment does not match the selected production variant.")


BatchMaterials = inlineformset_factory(
    Batch, BatchMaterial, form=BatchMaterialForm, formset=BatchMaterialsBase,
    extra=1, max_num=50, validate_max=True, absolute_max=50,
)


class RecipeForm(forms.ModelForm):
    quantity = forms.DecimalField(
        label="Material quantity per produced item in base units", max_digits=15, decimal_places=6,
        min_value=Decimal("0.000001"),
    )

    class Meta:
        model = RecipeLine
        fields = ("material", "quantity")

    def __init__(self, *args, variant, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.variant = variant
        self.fields["material"].queryset = Material.objects.filter(active=True).order_by("name")
        if self.instance.pk:
            self.initial["quantity"] = Decimal(self.instance.microunits_per_item) / MICRO

    def clean(self):
        data = super().clean()
        material, quantity = data.get("material"), data.get("quantity")
        if not material or quantity is None:
            return data
        if material.garment_variant_id and material.garment_variant_id != self.instance.variant_id:
            self.add_error("material", "This raw garment does not match this variant.")
        elif material.base_unit == "piece" and quantity != quantity.to_integral_value():
            self.add_error("quantity", "Piece quantities must be whole.")
        elif RecipeLine.objects.filter(variant=self.instance.variant, material=material).exclude(pk=self.instance.pk).exists():
            self.add_error("material", "The recipe already contains this material.")
        else:
            self.instance.microunits_per_item = int(quantity * MICRO)
        return data


class BatchCostForm(forms.Form):
    produced = forms.IntegerField(label="Planned units", min_value=1, max_value=10_000_000)
    defective = forms.IntegerField(label="Expected defective units", min_value=0, max_value=10_000_000, initial=0)
    materials = CostInput("Materials per produced unit (IQD)", initial=0)
    printing = CostInput("Printing per produced unit (IQD)", initial=0)
    packaging = CostInput("Packaging per produced unit (IQD)", initial=0)
    labor = CostInput("Direct labor per batch (IQD)", initial=0)
    other = CostInput("Other direct charges per batch (IQD)", initial=0)
    price = CostInput("Selling price per unit (IQD)", initial=0)

    def clean(self):
        data = super().clean()
        if {"produced", "defective"} <= data.keys() and data["defective"] > data["produced"]:
            self.add_error("defective", "Defects cannot exceed planned units.")
        return data


class SmartPriceForm(forms.Form):
    batch = forms.ModelChoiceField(queryset=Batch.objects.none(), required=False, label="Historical batch")
    manual_cost = CostInput("Manual unit cost (IQD)", required=False)
    margin = forms.DecimalField(label="Target gross margin (%)", min_value=0, max_value=Decimal("99.99"), decimal_places=2)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["batch"].queryset = Batch.objects.filter(
            status=Batch.Status.COMPLETED, sellable_units__gt=0,
        ).order_by("-business_date", "-pk")

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        batch, manual = data["batch"], data["manual_cost"]
        if (batch is None) == (manual is None):
            raise forms.ValidationError("Choose one historical batch or enter one manual cost.")
        cost = Decimal(batch.total_cost_minor) / 100 / batch.sellable_units if batch else manual
        if cost <= 0:
            raise forms.ValidationError("Unit cost must be greater than zero.")
        data["unit_cost"] = cost
        return data
