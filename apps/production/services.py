from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.models import Activity
from apps.finance.amounts import issue_value
from apps.inventory.models import Material, RawMovement
from apps.inventory.services import MICRO, MAX_SQLITE_INTEGER, latest_raw_movement, sync_material_alert, sync_variant_alert
from apps.production.models import Batch, BatchLoss, FinishedMovement
from apps.reports.targets import maybe_notify_target


def _audit(batch, action, actor, reason=""):
    Activity.objects.create(
        actor=actor, entity="batch", action=action, reference=batch.code, summary=reason,
    )


def _issue(batch, line, planned):
    material = Material.objects.get(pk=line.material_id)
    if not material.active:
        raise ValidationError(f"{material.sku} is archived.")
    if material.garment_variant_id and material.garment_variant_id != batch.variant_id:
        raise ValidationError(f"{material.sku} does not match this garment variant.")
    units = line.used_microunits
    if material.base_unit == "piece" and units % MICRO:
        raise ValidationError(f"{material.sku} must be issued in whole pieces.")
    if not 0 < units <= material.stock_microunits:
        raise ValidationError(f"Insufficient stock for {material.sku}.")
    latest_raw_movement(material, batch.business_date)
    cost = int(issue_value(
        Decimal(material.value_minor) / 100, Decimal(material.stock_microunits), Decimal(units),
    ) * 100)
    changed = Material.objects.filter(
        pk=material.pk, stock_microunits__gte=units, value_minor__gte=cost,
    ).update(stock_microunits=F("stock_microunits") - units, value_minor=F("value_minor") - cost)
    if changed != 1:
        raise ValidationError(f"Stock for {material.sku} changed. Review the batch and retry.")
    material.stock_microunits -= units
    material.value_minor -= cost
    line.cost_minor = cost
    line.component = material.cost_component
    line.planned_microunits = planned
    line.save(update_fields=["cost_minor", "component", "planned_microunits", "updated_at"])
    RawMovement.objects.create(
        material=material, batch_material=line, business_date=batch.business_date,
        quantity_delta=-units, value_delta_minor=-cost,
        stock_after=material.stock_microunits, value_after_minor=material.value_minor,
    )
    sync_material_alert(material)
    return cost


@transaction.atomic
def complete_batch(batch_id, *, actor):
    batch = Batch.objects.select_related("variant__product__category").get(pk=batch_id)
    if batch.status != Batch.Status.DRAFT:
        raise ValidationError("Only a draft batch can be completed.")
    if batch.business_date > timezone.localdate():
        raise ValidationError("A batch cannot be completed with a future production date.")
    if not batch.produced_units:
        raise ValidationError("Enter the actual units produced before completing the batch.")
    product = batch.variant.product
    if not (batch.variant.active and product.active and product.category.active):
        raise ValidationError("The variant, product, and category must be active.")
    direct_cost = batch.printing_minor + batch.packaging_minor + batch.labor_minor + batch.other_minor
    recipe = list(batch.variant.recipe.select_related("material").order_by("pk"))
    planned = {line.material_id: line.microunits_per_item * batch.produced_units for line in recipe}
    batch.recipe_snapshot = [
        {"sku": line.material.sku, "base_unit": line.material.base_unit,
         "microunits_per_item": line.microunits_per_item}
        for line in recipe
    ]
    materials = batch.materials.order_by("pk")
    if any(planned.get(line.material_id, 0) > MAX_SQLITE_INTEGER for line in materials):
        raise ValidationError("The planned material quantity exceeds the supported amount.")
    total = direct_cost + sum(_issue(batch, line, planned.get(line.material_id, 0)) for line in materials)
    if total > MAX_SQLITE_INTEGER:
        raise ValidationError("The total cost exceeds the supported amount.")

    batch.total_cost_minor = total
    batch.on_hand = batch.sellable_units
    batch.stock_value_minor = total if batch.sellable_units else 0
    batch.status = Batch.Status.COMPLETED
    batch.save(update_fields=["total_cost_minor", "on_hand", "stock_value_minor", "recipe_snapshot", "status", "updated_at"])
    if batch.sellable_units:
        FinishedMovement.objects.create(
            batch=batch, kind=FinishedMovement.Kind.PRODUCTION, business_date=batch.business_date,
            units_delta=batch.sellable_units, value_delta_minor=total,
            on_hand_after=batch.sellable_units, reserved_after=0, value_after_minor=total,
        )
    else:
        BatchLoss.objects.create(batch=batch, business_date=batch.business_date, amount_minor=total)
    sync_variant_alert(batch.variant)
    _audit(batch, "complete", actor)
    return batch


def _reverse_issue(batch, line, business_date):
    material = Material.objects.get(pk=line.material_id)
    issue = latest_raw_movement(material, business_date)
    if not issue or issue.batch_material_id != line.pk or issue.reversal_of_id:
        raise ValidationError(f"{material.sku} has subsequent stock activity and cannot be restored safely.")
    material.stock_microunits -= issue.quantity_delta
    material.value_minor -= issue.value_delta_minor
    material.save(update_fields=["stock_microunits", "value_minor", "updated_at"])
    RawMovement.objects.create(
        material=material, batch_material=line, reversal_of=issue, business_date=business_date,
        quantity_delta=-issue.quantity_delta, value_delta_minor=-issue.value_delta_minor,
        stock_after=material.stock_microunits, value_after_minor=material.value_minor,
    )
    sync_material_alert(material)


@transaction.atomic
def void_batch(batch_id, *, actor, business_date, reason):
    batch = Batch.objects.select_related("variant__product").get(pk=batch_id)
    if batch.status != Batch.Status.COMPLETED:
        raise ValidationError("Only a completed batch can be voided.")
    if not reason.strip():
        raise ValidationError("Enter a reason for voiding the batch.")
    if not batch.business_date <= business_date <= timezone.localdate():
        raise ValidationError("The reversal date must be on or after production and no later than today.")
    if batch.allocations.exists() or batch.reserved or batch.on_hand != batch.sellable_units:
        raise ValidationError("The batch has order allocations or stock that is no longer available.")
    if batch.stock_value_minor != (batch.total_cost_minor if batch.sellable_units else 0):
        raise ValidationError("The finished stock value has changed since production.")
    for line in batch.materials.order_by("pk"):
        _reverse_issue(batch, line, business_date)
    if batch.sellable_units:
        FinishedMovement.objects.create(
            batch=batch, kind=FinishedMovement.Kind.VOID, business_date=business_date,
            units_delta=-batch.on_hand, value_delta_minor=-batch.stock_value_minor,
            on_hand_after=0, reserved_after=0, value_after_minor=0,
        )
    else:
        loss = batch.loss
        loss.reversal_date = business_date
        loss.save(update_fields=["reversal_date", "updated_at"])
    batch.on_hand = 0
    batch.stock_value_minor = 0
    batch.status = Batch.Status.VOID
    batch.save(update_fields=["on_hand", "stock_value_minor", "status", "updated_at"])
    sync_variant_alert(batch.variant)
    _audit(batch, "void", actor, reason)
    maybe_notify_target(business_date)
    return batch
