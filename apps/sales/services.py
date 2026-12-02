from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.urls import reverse

from apps.core.models import Activity, BusinessProfile, Notice
from apps.finance.amounts import issue_value
from apps.inventory.services import MAX_SQLITE_INTEGER, sync_variant_alert
from apps.production.models import Batch, FinishedMovement
from apps.reports.periods import business_today
from apps.reports.targets import maybe_notify_target
from apps.sales.models import Allocation, Invoice, Order, ReturnLine


def _date(order, business_date, *, since_confirmation=False):
    earliest = order.confirmed_date if since_confirmation else order.business_date
    if not earliest <= business_date <= business_today():
        raise ValidationError("Enter a business date within the permitted range for this order.")


def _allocations(order, *, validate=False):
    for line in order.lines.filter(retired=False).select_related("variant__product__category").order_by("pk"):
        allocations = list(line.allocations.filter(retired=False).order_by("batch_id", "pk"))
        if validate:
            product = line.variant.product
            if not (line.variant.active and product.active and product.category.active):
                raise ValidationError(f"{line.variant.sku} is archived.")
            if sum(allocation.quantity for allocation in allocations) != line.quantity:
                raise ValidationError(f"Select batches for all {line.quantity} units of {line.variant.sku}.")
        yield from ((line, allocation) for allocation in allocations)


def _matching_batch(line, allocation, business_date):
    batch = Batch.objects.get(pk=allocation.batch_id)
    if batch.status != Batch.Status.COMPLETED or batch.variant_id != line.variant_id:
        raise ValidationError(f"Batch {batch.code} is not a completed batch for {line.variant.sku}.")
    latest = batch.movements.order_by("-business_date", "-pk").first()
    if business_date < batch.business_date or (latest and business_date < latest.business_date):
        raise ValidationError(f"Batch {batch.code} has newer stock activity.")
    return batch


def _move_reservation(line, allocation, *, kind, direction, business_date):
    batch = _matching_batch(line, allocation, business_date)
    delta = direction * allocation.quantity
    rows = Batch.objects.filter(pk=batch.pk, status=Batch.Status.COMPLETED)
    if direction > 0:
        rows = rows.filter(on_hand__gte=F("reserved") + allocation.quantity)
    else:
        rows = rows.filter(reserved__gte=allocation.quantity)
    if rows.update(reserved=F("reserved") + delta) != 1:
        raise ValidationError(f"Batch {batch.code} does not have enough stock for this action.")
    FinishedMovement.objects.create(
        batch=batch, allocation=allocation, kind=kind, business_date=business_date,
        reserved_delta=delta, on_hand_after=batch.on_hand, reserved_after=batch.reserved + delta,
        value_after_minor=batch.stock_value_minor,
    )


def _set_status(order, status, actor, action):
    order.status = status
    order.save(update_fields=["status", "confirmed_date", "updated_at"])
    Activity.objects.create(actor=actor, action=action, entity="order", reference=order.number)
    return order


@transaction.atomic
def confirm_order(order_id, *, actor, business_date):
    order = Order.objects.select_related("customer").get(pk=order_id)
    if order.status != Order.Status.PENDING:
        raise ValidationError("Only a pending order can be confirmed.")
    _date(order, business_date)
    if order.customer and not order.customer.active:
        raise ValidationError("The order customer is archived.")
    if not order.lines.filter(retired=False).exists():
        raise ValidationError("Add an order line before confirming.")
    variants = {}
    for line, allocation in _allocations(order, validate=True):
        _move_reservation(
            line, allocation, kind=FinishedMovement.Kind.RESERVE, direction=1, business_date=business_date,
        )
        variants[line.variant_id] = line.variant
    for variant in variants.values():
        sync_variant_alert(variant)
    order.confirmed_date = business_date
    return _set_status(order, Order.Status.CONFIRMED, actor, "confirm")


def _release_reservations(order, business_date):
    _date(order, business_date, since_confirmation=True)
    variants = {}
    for line, allocation in _allocations(order):
        _move_reservation(
            line, allocation, kind=FinishedMovement.Kind.RELEASE, direction=-1, business_date=business_date,
        )
        variants[line.variant_id] = line.variant
    for variant in variants.values():
        sync_variant_alert(variant)


@transaction.atomic
def release_order(order_id, *, actor, business_date):
    order = Order.objects.get(pk=order_id)
    if order.status != Order.Status.CONFIRMED:
        raise ValidationError("Only a confirmed order can release a reservation.")
    _release_reservations(order, business_date)
    order.confirmed_date = None
    return _set_status(order, Order.Status.PENDING, actor, "release")


@transaction.atomic
def cancel_order(order_id, *, actor, business_date):
    order = Order.objects.get(pk=order_id)
    if order.status == Order.Status.CONFIRMED:
        _release_reservations(order, business_date)
    elif order.status == Order.Status.PENDING:
        _date(order, business_date)
    else:
        raise ValidationError("Only a pending or confirmed order can be cancelled.")
    return _set_status(order, Order.Status.CANCELLED, actor, "cancel")


def _portion(value, balance_units, units):
    return int(issue_value(Decimal(value) / 100, Decimal(balance_units), Decimal(units)) * 100)


def _cost_components(batch):
    balance = {
        "materials": 0, "printing": batch.printing_minor, "packaging": batch.packaging_minor,
        "labor": batch.labor_minor, "other": batch.other_minor,
    }
    for material in batch.materials.all():
        balance[material.component] += material.cost_minor
    for components in batch.allocations.filter(cost_minor__isnull=False).values_list("cost_components", flat=True):
        for name, cost in components.items():
            balance[name] -= cost
    for components in ReturnLine.objects.filter(
        allocation__batch=batch, condition=ReturnLine.Condition.RESTOCKABLE,
    ).values_list("cost_components", flat=True):
        for name, cost in components.items():
            balance[name] += cost
    if min(balance.values()) < 0 or sum(balance.values()) != batch.stock_value_minor:
        raise ValidationError(f"Cost components for {batch.code} do not reconcile with stock.")
    return balance


def _split_cost(balance, available, quantity, total):
    whole = {}
    remainders = {}
    for name, value in balance.items():
        whole[name], remainders[name] = divmod(value * quantity, available)
    residual = total - sum(whole.values())
    for name in sorted(remainders, key=lambda n: (-remainders[n], n))[:residual]:
        whole[name] += 1
    return whole


def _post_allocation(line, allocation, net, business_date):
    batch = _matching_batch(line, allocation, business_date)
    units = allocation.quantity
    if units > batch.reserved or units > batch.on_hand:
        raise ValidationError(f"Batch {batch.code} no longer has the required reservation.")
    cogs = _portion(batch.stock_value_minor, batch.on_hand, units)
    components = _split_cost(_cost_components(batch), batch.on_hand, units, cogs)
    changed = Batch.objects.filter(
        pk=batch.pk, status=Batch.Status.COMPLETED, reserved__gte=units,
        on_hand__gte=units, stock_value_minor__gte=cogs,
    ).update(
        reserved=F("reserved") - units, on_hand=F("on_hand") - units,
        stock_value_minor=F("stock_value_minor") - cogs,
    )
    if changed != 1:
        raise ValidationError(f"Stock for batch {batch.code} changed. Review the order and retry.")
    allocation.net_minor = net
    allocation.cost_minor = cogs
    allocation.cost_components = components
    allocation.save(update_fields=["net_minor", "cost_minor", "cost_components", "updated_at"])
    FinishedMovement.objects.create(
        batch=batch, allocation=allocation, kind=FinishedMovement.Kind.SALE, business_date=business_date,
        units_delta=-units, reserved_delta=-units, value_delta_minor=-cogs,
        on_hand_after=batch.on_hand - units, reserved_after=batch.reserved - units,
        value_after_minor=batch.stock_value_minor - cogs,
    )


def _line_snapshot(line):
    variant = line.variant
    line.product_name = variant.product.name
    line.variant_label = " / ".join(value for value in (variant.color, variant.size) if value)
    line.sku = variant.sku
    line.save(update_fields=["product_name", "variant_label", "sku", "updated_at"])
    return {
        "name": line.product_name, "variant": line.variant_label, "sku": line.sku,
        "quantity": line.quantity, "price_minor": line.price_minor, "discount_minor": line.discount_minor,
    }


@transaction.atomic
def complete_order(order_id, *, actor, business_date):
    order = Order.objects.select_related("customer").get(pk=order_id)
    if order.status != Order.Status.CONFIRMED:
        raise ValidationError("Only a confirmed order can be completed.")
    _date(order, business_date, since_confirmation=True)
    lines = list(order.lines.filter(retired=False).select_related("variant__product").order_by("pk"))
    invoice_rows = []
    invoice_total = 0
    variants = {}
    if not lines:
        raise ValidationError("The confirmed order has no lines.")
    for line in lines:
        allocations = list(Allocation.objects.filter(line=line, retired=False).order_by("batch_id", "pk"))
        if not allocations or sum(a.quantity for a in allocations) != line.quantity:
            raise ValidationError("The order allocations no longer match the confirmed quantities.")
        remaining_value = line.quantity * line.price_minor - line.discount_minor
        remaining_units = line.quantity
        gross = line.quantity * line.price_minor
        invoice_total += remaining_value
        if max(gross, invoice_total) > MAX_SQLITE_INTEGER:
            raise ValidationError("The invoice exceeds the supported amount.")
        for allocation in allocations:
            net = _portion(remaining_value, remaining_units, allocation.quantity)
            _post_allocation(line, allocation, net, business_date)
            remaining_value -= net
            remaining_units -= allocation.quantity
        invoice_rows.append(_line_snapshot(line))
        variants[line.variant_id] = line.variant
    customer = order.customer
    profile = BusinessProfile.objects.first()
    Invoice.objects.create(
        order=order, number=f"INV-{order.pk:08d}", business_date=business_date, total_minor=invoice_total,
        snapshot={
            "business": {
                "name": profile.name, "address": profile.address,
                "contact": profile.contact, "invoice_details": profile.invoice_details,
            } if profile else {"name": "COSTRA"},
            "customer": {
                "name": customer.name, "contact": customer.contact, "address": customer.address,
            } if customer else {"name": "Walk-in customer"},
            "order_number": order.number,
            "lines": invoice_rows,
        },
    )
    for variant in variants.values():
        sync_variant_alert(variant)
    order.completed_date = business_date
    order.status = Order.Status.COMPLETED
    order.save(update_fields=["completed_date", "status", "updated_at"])
    Activity.objects.create(actor=actor, action="complete", entity="order", reference=order.number)
    Notice.objects.get_or_create(
        key=f"order-completed-{order.pk}",
        defaults={"message": f"Order {order.number} completed.", "url": reverse("order_detail", args=[order.pk])},
    )
    maybe_notify_target(business_date)
    return order
