from django.db import models
from django.db.models import F, Q

from apps.core.models import TimestampedModel


class Customer(TimestampedModel):
    name = models.CharField(max_length=150)
    contact = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Order(TimestampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    number = models.CharField(max_length=64, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, null=True, blank=True)
    business_date = models.DateField(db_index=True)
    confirmed_date = models.DateField(null=True, blank=True)
    completed_date = models.DateField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=12, choices=Status, default=Status.PENDING)
    notes = models.TextField(blank=True)

    def __str__(self):
        return self.number

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(status__in=["confirmed", "completed"]) | Q(confirmed_date__isnull=False),
                name="sales_order_requires_confirmation_date",
            ),
            models.CheckConstraint(
                condition=Q(status="completed", completed_date__isnull=False)
                | (~Q(status="completed") & Q(completed_date__isnull=True)),
                name="sales_order_completion_date_matches_status",
            ),
            models.CheckConstraint(
                condition=Q(completed_date__isnull=True) | Q(completed_date__gte=F("confirmed_date")),
                name="sales_order_completion_after_confirmation",
            ),
        ]


class OrderLine(TimestampedModel):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="lines")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    price_minor = models.PositiveBigIntegerField()
    discount_minor = models.PositiveBigIntegerField(default=0)
    product_name = models.CharField(max_length=150, blank=True)
    variant_label = models.CharField(max_length=150, blank=True)
    sku = models.CharField(max_length=64, blank=True)
    retired = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_line_quantity_positive"),
            models.CheckConstraint(
                condition=Q(discount_minor__lte=F("price_minor") * F("quantity")),
                name="sales_line_discount_within_gross",
            ),
        ]


class Allocation(TimestampedModel):
    line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, related_name="allocations")
    batch = models.ForeignKey("production.Batch", on_delete=models.PROTECT, related_name="allocations")
    quantity = models.PositiveIntegerField()
    net_minor = models.PositiveBigIntegerField(null=True)
    cost_minor = models.PositiveBigIntegerField(null=True)
    cost_components = models.JSONField(default=dict, blank=True)
    retired = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["line", "batch"], condition=Q(retired=False), name="sales_one_allocation_per_line_batch",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_allocation_quantity_positive"),
        ]


class Return(TimestampedModel):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="returns")
    number = models.CharField(max_length=64, unique=True)
    business_date = models.DateField(db_index=True)
    reason = models.TextField()


class ReturnLine(TimestampedModel):
    class Condition(models.TextChoices):
        RESTOCKABLE = "restockable", "Restockable"
        DAMAGED = "damaged", "Damaged"

    return_record = models.ForeignKey(Return, on_delete=models.PROTECT, related_name="lines")
    allocation = models.ForeignKey(Allocation, on_delete=models.PROTECT, related_name="return_lines")
    quantity = models.PositiveIntegerField()
    condition = models.CharField(max_length=12, choices=Condition)
    credit_minor = models.PositiveBigIntegerField()
    cost_minor = models.PositiveBigIntegerField()
    cost_components = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="sales_return_quantity_positive"),
            models.CheckConstraint(
                condition=Q(condition__in=["restockable", "damaged"]), name="sales_return_valid_condition"
            ),
        ]


class Payment(TimestampedModel):
    class Direction(models.TextChoices):
        PAYMENT = "payment", "Payment"
        REFUND = "refund", "Refund"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payments")
    business_date = models.DateField(db_index=True)
    direction = models.CharField(max_length=7, choices=Direction)
    amount_minor = models.PositiveBigIntegerField()
    method = models.CharField(max_length=60)
    reference = models.CharField(max_length=120, blank=True)
    posting_key = models.UUIDField(unique=True)
    compensates = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True)

    def __str__(self):
        return f"{self.business_date} · {self.get_direction_display()} · {self.amount_minor // 100}.{self.amount_minor % 100:02d} IQD"

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="sales_payment_amount_positive"),
            models.CheckConstraint(
                condition=Q(direction__in=["payment", "refund"]), name="sales_payment_valid_direction"
            ),
        ]


class Invoice(TimestampedModel):
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="invoice")
    number = models.CharField(max_length=64, unique=True)
    business_date = models.DateField()
    total_minor = models.PositiveBigIntegerField()
    snapshot = models.JSONField()


class CreditNote(TimestampedModel):
    return_record = models.OneToOneField(Return, on_delete=models.PROTECT, related_name="credit_note")
    number = models.CharField(max_length=64, unique=True)
    business_date = models.DateField()
    total_minor = models.PositiveBigIntegerField()
    snapshot = models.JSONField()
