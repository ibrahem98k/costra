from django.db import models

from apps.core.models import TimestampedModel
from apps.inventory.units import BASE_UNITS, UNITS


class Material(TimestampedModel):
    class CostComponent(models.TextChoices):
        MATERIALS = "materials", "Materials"
        PRINTING = "printing", "Printing"
        PACKAGING = "packaging", "Packaging"
        OTHER = "other", "Other"

    sku = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=80)
    garment_variant = models.ForeignKey(
        "catalog.Variant", on_delete=models.PROTECT, null=True, blank=True, related_name="raw_garments",
    )
    cost_component = models.CharField(max_length=12, choices=CostComponent, default=CostComponent.MATERIALS)
    base_unit = models.CharField(max_length=5, choices=[(unit, unit) for unit in BASE_UNITS])
    stock_microunits = models.PositiveBigIntegerField(default=0)
    value_minor = models.PositiveBigIntegerField(default=0)
    reorder_microunits = models.PositiveBigIntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(stock_microunits__gt=0) | models.Q(value_minor=0),
                name="inventory_material_zero_stock_zero_value",
            ),
            models.CheckConstraint(
                condition=models.Q(base_unit__in=BASE_UNITS),
                name="inventory_material_valid_base_unit",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.sku})"


class Supplier(TimestampedModel):
    name = models.CharField(max_length=150, unique=True)
    contact = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Purchase(TimestampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"
        VOID = "void", "Void"

    reference = models.CharField(max_length=64, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchases")
    business_date = models.DateField(db_index=True)
    status = models.CharField(max_length=8, choices=Status, default=Status.DRAFT)
    notes = models.TextField(blank=True)


class PurchaseLine(TimestampedModel):
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, related_name="lines")
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="purchase_lines")
    input_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    input_unit = models.CharField(max_length=5, choices=[(unit, unit) for unit in UNITS])
    price_per_input_unit = models.DecimalField(max_digits=18, decimal_places=6)
    received_microunits = models.PositiveBigIntegerField(null=True, blank=True)
    cost_minor = models.PositiveBigIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(input_quantity__gt=0, price_per_input_unit__gte=0),
                name="inventory_purchase_line_input_valid",
            ),
        ]


class RawMovement(TimestampedModel):
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="movements")
    purchase_line = models.ForeignKey(PurchaseLine, on_delete=models.PROTECT, null=True)
    batch_material = models.ForeignKey("production.BatchMaterial", on_delete=models.PROTECT, null=True)
    reversal_of = models.OneToOneField("self", on_delete=models.PROTECT, null=True)
    business_date = models.DateField()
    quantity_delta = models.BigIntegerField()
    value_delta_minor = models.BigIntegerField()
    stock_after = models.PositiveBigIntegerField()
    value_after_minor = models.PositiveBigIntegerField()

    class Meta:
        indexes = [models.Index(fields=["material", "business_date", "id"])]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(purchase_line__isnull=False, batch_material__isnull=True)
                    | models.Q(purchase_line__isnull=True, batch_material__isnull=False)
                ),
                name="inventory_movement_has_one_source",
            ),
            models.CheckConstraint(
                condition=(models.Q(quantity_delta__gt=0, value_delta_minor__gte=0)
                           | models.Q(quantity_delta__lt=0, value_delta_minor__lte=0)),
                name="inventory_movement_direction",
            ),
        ]


class LowStockAlert(TimestampedModel):
    material = models.ForeignKey(Material, on_delete=models.PROTECT, null=True, blank=True)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT, null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(material__isnull=False, variant__isnull=True)
                    | models.Q(material__isnull=True, variant__isnull=False)
                ),
                name="inventory_alert_has_one_stock_source",
            ),
            models.UniqueConstraint(
                fields=["material"], condition=models.Q(resolved_at__isnull=True, material__isnull=False),
                name="inventory_one_open_material_alert",
            ),
            models.UniqueConstraint(
                fields=["variant"], condition=models.Q(resolved_at__isnull=True, variant__isnull=False),
                name="inventory_one_open_variant_alert",
            ),
        ]
