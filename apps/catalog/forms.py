from decimal import Decimal

from django import forms
from django.urls import reverse

from apps.catalog.models import Category, Product, Variant
from apps.core.images import StoredImage, clean_raster, raster_field
from apps.core.models import BusinessProfile


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "active")


class ProductForm(forms.ModelForm):
    default_price = forms.DecimalField(label="Default price (IQD)", min_value=0, max_digits=13, decimal_places=2)
    image = raster_field()

    class Meta:
        model = Product
        fields = (
            "name", "sku", "category", "garment_type", "fabric", "gsm", "print_method",
            "print_placement", "design_reference", "default_price", "image", "description", "active",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        categories = Category.objects.filter(active=True)
        if self.instance.pk:
            categories = categories | Category.objects.filter(pk=self.instance.category_id)
            self.initial["default_price"] = Decimal(self.instance.default_price_minor) / 100
            if self.instance.image:
                self.initial["image"] = StoredImage(self.instance.image, reverse("product_image", args=[self.instance.pk]))
        self.fields["category"].queryset = categories.order_by("name")

    def clean_image(self):
        return clean_raster(self.cleaned_data["image"], self.instance.image)

    def save(self, commit=True):
        self.instance.default_price_minor = int(self.cleaned_data["default_price"] * 100)
        return super().save(commit)


class VariantForm(forms.ModelForm):
    override_price = forms.DecimalField(
        label="Price override (IQD)", required=False, min_value=0, max_digits=13, decimal_places=2,
    )

    class Meta:
        model = Variant
        fields = ("sku", "color", "size", "override_price", "stock_threshold", "active")

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.product = product
        if not self.instance.pk:
            profile = BusinessProfile.objects.first()
            if profile:
                self.initial["stock_threshold"] = profile.default_variant_threshold
        if self.instance.override_price_minor is not None:
            self.initial["override_price"] = Decimal(self.instance.override_price_minor) / 100

    def clean(self):
        data = super().clean()
        if "color" in data and "size" in data:
            same = Variant.objects.filter(
                product=self.instance.product, color__iexact=data["color"], size__iexact=data["size"],
            ).exclude(pk=self.instance.pk)
            if same.exists():
                self.add_error("size", "This product already has a variant with that color and size.")
        return data

    def save(self, commit=True):
        amount = self.cleaned_data["override_price"]
        self.instance.override_price_minor = int(amount * 100) if amount is not None else None
        return super().save(commit)
