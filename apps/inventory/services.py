from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.core.models import Activity
from apps.finance.amounts import money
from apps.inventory.models import LowStockAlert, Material, Purchase, RawMovement
from apps.inventory.units import to_base

MICRO = Decimal("1000000")
MAX_SQLITE_INTEGER = 2**63 - 1


def _sync_alert(low, **source):
    open_alerts = LowStockAlert.objects.filter(resolved_at__isnull=True, **source)
    if low:
        open_alerts.get_or_create(**source)
    else:
        now = timezone.now()
        open_alerts.update(resolved_at=now, updated_at=now)


def sync_material_alert(material):
    _sync_alert(
        material.active and material.stock_microunits <= material.reorder_microunits,
        material=material,
    )


def sync_variant_alert(variant):
    available = variant.batches.filter(status="completed").aggregate(
        total=Sum(F("on_hand") - F("reserved"), default=0)
    )["total"]
    _sync_alert(
        variant.active and variant.product.active and available <= variant.stock_threshold,
        variant=variant,
    )


def latest_raw_movement(material, proposed):
    latest = RawMovement.objects.filter(material=material).order_by("-business_date", "-id").first()
    if latest and proposed < latest.business_date:
        raise ValidationError(f"{material.sku} has a newer stock movement.")
    return latest


def _record_receipt(purchase, line):
    material = Material.objects.get(pk=line.material_id)
    if not material.active:
        raise ValidationError(f"{material.sku} is archived.")
    latest_raw_movement(material, purchase.business_date)
    try:
        quantity = to_base(line.input_quantity, line.input_unit, material.base_unit) * MICRO
    except ValueError as exc:
        raise ValidationError(f"{material.sku}: {exc}") from exc
    if quantity != quantity.to_integral_value():
        raise ValidationError(f"{material.sku} exceeds the supported quantity precision.")
    units = int(quantity)
    cost = int(money(line.input_quantity * line.price_per_input_unit) * 100)
    stock, value = material.stock_microunits + units, material.value_minor + cost
    if max(stock, value) > MAX_SQLITE_INTEGER:
        raise ValidationError(f"{material.sku} exceeds the supported stock balance.")

    Material.objects.filter(pk=material.pk).update(
        stock_microunits=F("stock_microunits") + units, value_minor=F("value_minor") + cost,
    )
    line.received_microunits = units
    line.cost_minor = cost
    line.save(update_fields=["received_microunits", "cost_minor", "updated_at"])
    RawMovement.objects.create(
        material=material, purchase_line=line, business_date=purchase.business_date,
        quantity_delta=units, value_delta_minor=cost, stock_after=stock, value_after_minor=value,
    )


def _audit(purchase, action, actor, summary=""):
    Activity.objects.create(
        actor=actor, action=action, entity="purchase", reference=purchase.reference, summary=summary,
    )


@transaction.atomic
def post_purchase(purchase_id, *, actor):
    purchase = Purchase.objects.select_related("supplier").get(pk=purchase_id)
    if purchase.status != Purchase.Status.DRAFT:
        raise ValidationError("Only draft purchases can be posted.")
    if purchase.business_date > timezone.localdate():
        raise ValidationError("Purchases cannot be posted with a future date.")
    if not purchase.supplier.active:
        raise ValidationError("The supplier is archived.")
    lines = list(purchase.lines.order_by("pk"))
    if not lines:
        raise ValidationError("Add at least one purchase line before posting.")
    for line in lines:
        _record_receipt(purchase, line)
    materials = Material.objects.filter(pk__in={line.material_id for line in lines})
    for material in materials:
        sync_material_alert(material)
    purchase.status = Purchase.Status.POSTED
    purchase.save(update_fields=["status", "updated_at"])
    _audit(purchase, "post", actor)
    return purchase


@transaction.atomic
def void_purchase(purchase_id, *, actor, business_date, reason):
    purchase = Purchase.objects.get(pk=purchase_id)
    if purchase.status != Purchase.Status.POSTED:
        raise ValidationError("Only posted purchases can be voided.")
    if not reason.strip():
        raise ValidationError("Enter the reason for voiding this purchase.")
    if not purchase.business_date <= business_date <= timezone.localdate():
        raise ValidationError("The reversal date must be on or after receipt and no later than today.")
    receipts = list(RawMovement.objects.filter(
        purchase_line__purchase=purchase, reversal_of__isnull=True,
    ).order_by("material_id", "-id"))
    if not receipts:
        raise ValidationError("The purchase has no recorded receipt movements.")
    material_ids = set()
    for receipt in receipts:
        material = Material.objects.get(pk=receipt.material_id)
        if material.pk not in material_ids:
            latest = latest_raw_movement(material, business_date)
            if latest is None or latest.pk != receipt.pk:
                raise ValidationError(f"{material.sku} has subsequent stock activity.")
            material_ids.add(material.pk)
        stock = material.stock_microunits - receipt.quantity_delta
        value = material.value_minor - receipt.value_delta_minor
        if stock < 0 or value < 0:
            raise ValidationError(f"{material.sku} cannot be restored safely.")
        material.stock_microunits = stock
        material.value_minor = value
        material.save(update_fields=["stock_microunits", "value_minor", "updated_at"])
        RawMovement.objects.create(
            material=material, purchase_line=receipt.purchase_line, reversal_of=receipt,
            business_date=business_date, quantity_delta=-receipt.quantity_delta,
            value_delta_minor=-receipt.value_delta_minor, stock_after=stock, value_after_minor=value,
        )
    for material in Material.objects.filter(pk__in=material_ids):
        sync_material_alert(material)
    purchase.status = Purchase.Status.VOID
    purchase.save(update_fields=["status", "updated_at"])
    _audit(purchase, "void", actor, reason)
    return purchase
