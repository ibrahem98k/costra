from django.db import models
from django.db.models import F, Q

from apps.core.models import TimestampedModel


class RecipeLine(TimestampedModel):
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT, related_name="recipe")
    material = models.ForeignKey("inventory.Material", on_delete=models.PROTECT)
    microunits_per_item = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["variant", "material"], name="production_recipe_variant_material"),
            models.CheckConstraint(condition=Q(microunits_per_item__gt=0), name="production_recipe_quantity"),
        ]


class Batch(TimestampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        COMPLETED = "completed", "Completed"
        VOID = "void", "Void"

    code = models.CharField(max_length=64, unique=True)
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT, related_name="batches")
    business_date = models.DateField(db_index=True)
    planned_units = models.PositiveIntegerField()
    produced_units = models.PositiveIntegerField(default=0)
    defective_units = models.PositiveIntegerField(default=0)
    sellable_units = models.PositiveIntegerField(default=0)
    on_hand = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)
    stock_value_minor = models.PositiveBigIntegerField(default=0)
    total_cost_minor = models.PositiveBigIntegerField(default=0)
    printing_minor = models.PositiveBigIntegerField(default=0)
    packaging_minor = models.PositiveBigIntegerField(default=0)
    labor_minor = models.PositiveBigIntegerField(default=0)
    other_minor = models.PositiveBigIntegerField(default=0)
    recipe_snapshot = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status, default=Status.DRAFT)

    def __str__(self):
        return self.code

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(planned_units__gt=0), name="production_batch_plan_positive"),
            models.CheckConstraint(
                condition=Q(produced_units=F("defective_units") + F("sellable_units")),
                name="production_batch_unit_balance",
            ),
            models.CheckConstraint(
                condition=Q(reserved__lte=F("on_hand"), on_hand__lte=F("sellable_units")),
                name="production_batch_stock_bounds",
            ),
            models.CheckConstraint(
                condition=Q(on_hand__gt=0) | Q(stock_value_minor=0),
                name="production_batch_zero_stock_zero_value",
            ),
            models.CheckConstraint(
                condition=~Q(status="completed") | Q(produced_units__gt=0),
                name="production_completed_batch_positive_output",
            ),
        ]


class BatchMaterial(TimestampedModel):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="materials")
    material = models.ForeignKey("inventory.Material", on_delete=models.PROTECT)
    planned_microunits = models.PositiveBigIntegerField(default=0)
    used_microunits = models.PositiveBigIntegerField()
    cost_minor = models.PositiveBigIntegerField(null=True, blank=True)
    component = models.CharField(max_length=24, default="materials")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["batch", "material"], name="production_batch_material_unique"),
            models.CheckConstraint(condition=Q(used_microunits__gt=0), name="production_material_used_positive"),
        ]


class FinishedMovement(TimestampedModel):
    class Kind(models.TextChoices):
        PRODUCTION = "production", "Production"
        VOID = "void", "Void production"
        RESERVE = "reserve", "Reserve"
        RELEASE = "release", "Release"
        SALE = "sale", "Sale"
        RETURN = "return", "Return"

    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=10, choices=Kind)
    business_date = models.DateField()
    allocation = models.ForeignKey("sales.Allocation", on_delete=models.PROTECT, null=True)
    return_line = models.OneToOneField("sales.ReturnLine", on_delete=models.PROTECT, null=True)
    units_delta = models.IntegerField(default=0)
    reserved_delta = models.IntegerField(default=0)
    value_delta_minor = models.BigIntegerField(default=0)
    on_hand_after = models.PositiveIntegerField()
    reserved_after = models.PositiveIntegerField()
    value_after_minor = models.PositiveBigIntegerField()

    class Meta:
        indexes = [models.Index(fields=["batch", "business_date", "id"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(reserved_after__lte=F("on_hand_after")),
                name="production_movement_reservation_bounds",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind__in=["production", "void"], allocation__isnull=True, return_line__isnull=True)
                    | Q(kind__in=["reserve", "release", "sale"], allocation__isnull=False, return_line__isnull=True)
                    | Q(kind="return", allocation__isnull=True, return_line__isnull=False)
                ),
                name="production_movement_valid_source",
            ),
        ]


class BatchLoss(TimestampedModel):
    batch = models.OneToOneField(Batch, on_delete=models.PROTECT, related_name="loss")
    business_date = models.DateField(db_index=True)
    amount_minor = models.PositiveBigIntegerField()
    reversal_date = models.DateField(null=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(reversal_date__isnull=True) | Q(reversal_date__gte=F("business_date")),
                name="production_loss_reversal_date_valid",
            ),
        ]
