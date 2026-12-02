from django.db import models

from apps.core.models import TimestampedModel


class Category(TimestampedModel):
    name = models.CharField(max_length=100, unique=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Product(TimestampedModel):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    garment_type = models.CharField(max_length=80)
    fabric = models.CharField(max_length=150, blank=True)
    gsm = models.PositiveSmallIntegerField(null=True, blank=True)
    print_method = models.CharField(max_length=80, blank=True)
    print_placement = models.CharField(max_length=120, blank=True)
    design_reference = models.CharField(max_length=120, blank=True)
    default_price_minor = models.PositiveBigIntegerField()
    image = models.ImageField(upload_to="products/", blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.sku})"


class Variant(TimestampedModel):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    sku = models.CharField(max_length=64, unique=True)
    color = models.CharField(max_length=50, blank=True)
    size = models.CharField(max_length=32, blank=True)
    override_price_minor = models.PositiveBigIntegerField(null=True, blank=True)
    stock_threshold = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "color", "size"], name="catalog_variant_product_color_size"
            ),
        ]

    def __str__(self):
        return self.sku
