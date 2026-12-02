from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.urls import reverse

from apps.core.models import Activity, Notice
from apps.inventory.services import sync_variant_alert
from apps.production.models import Batch, FinishedMovement
from apps.reports.periods import business_today
from apps.reports.targets import maybe_notify_target
from apps.sales.models import Allocation, CreditNote, Order, Payment, Return, ReturnLine
from apps.sales.services import _portion, _split_cost


@dataclass(frozen=True)
class Balance:
    invoice: int
    credits: int
    cash: int

    @property
    def due(self):
        return self.invoice - self.credits - self.cash


def order_balance(order):
    credits = sum(ReturnLine.objects.filter(return_record__order=order).values_list("credit_minor", flat=True))
    cash = sum(
        amount if direction == Payment.Direction.PAYMENT else -amount
        for direction, amount in order.payments.values_list("direction", "amount_minor")
    )
    return Balance(order.invoice.total_minor, credits, cash)


def _completed(order, business_date):
    if order.status != Order.Status.COMPLETED:
        raise ValidationError("Complete the order before posting this transaction.")
    if not order.completed_date <= business_date <= business_today():
        raise ValidationError("Enter a date from order completion through today.")


def _stock_return(line, business_date):
    batch = Batch.objects.get(pk=line.allocation.batch_id)
    prior = batch.movements.order_by("-business_date", "-pk").first()
    if prior and business_date < prior.business_date:
        raise ValidationError(f"Batch {batch.code} has newer stock activity.")
    if Batch.objects.filter(
        pk=batch.pk, status=Batch.Status.COMPLETED, on_hand__lte=F("sellable_units") - line.quantity,
    ).update(
        on_hand=F("on_hand") + line.quantity, stock_value_minor=F("stock_value_minor") + line.cost_minor,
    ) != 1:
        raise ValidationError(f"Batch {batch.code} cannot accept the return.")
    FinishedMovement.objects.create(
        batch=batch, return_line=line, kind=FinishedMovement.Kind.RETURN, business_date=business_date,
        units_delta=line.quantity, on_hand_after=batch.on_hand + line.quantity, reserved_after=batch.reserved,
        value_delta_minor=line.cost_minor, value_after_minor=batch.stock_value_minor + line.cost_minor,
    )
    sync_variant_alert(batch.variant)


@transaction.atomic
def post_return(order_id, *, actor, business_date, reason, allocation_id, quantity, condition, posting_key):
    order = Order.objects.get(pk=order_id)
    _completed(order, business_date)
    if not reason.strip() or type(quantity) is not int or quantity < 1 or condition not in ReturnLine.Condition.values:
        raise ValidationError("Enter a positive whole quantity, condition, and reason.")
    number = f"RET-{posting_key.hex.upper()}"
    if Return.objects.filter(number=number).exists():
        raise ValidationError("This return was already posted.")
    allocation = Allocation.objects.filter(
        pk=allocation_id, line__order=order, retired=False, line__retired=False, cost_minor__isnull=False,
    ).select_related("line").first()
    if not allocation:
        raise ValidationError("Select a posted allocation from this order.")
    prior = list(allocation.return_lines.select_related("return_record"))
    if any(row.return_record.business_date > business_date for row in prior):
        raise ValidationError("A newer return already exists for this allocation.")
    available = allocation.quantity - sum(row.quantity for row in prior)
    if quantity > available:
        raise ValidationError(f"Only {available} unit(s) can still be returned from this allocation.")
    net = allocation.net_minor - sum(row.credit_minor for row in prior)
    cost = allocation.cost_minor - sum(row.cost_minor for row in prior)
    remaining = allocation.cost_components.copy()
    for row in prior:
        for name, value in row.cost_components.items():
            remaining[name] -= value
    credit_minor = _portion(net, available, quantity)
    cost_minor = _portion(cost, available, quantity)
    returned = Return.objects.create(order=order, number=number, business_date=business_date, reason=reason)
    line = ReturnLine.objects.create(
        return_record=returned, allocation=allocation, quantity=quantity, condition=condition,
        credit_minor=credit_minor, cost_minor=cost_minor,
        cost_components=_split_cost(remaining, available, quantity, cost_minor),
    )
    if condition == ReturnLine.Condition.RESTOCKABLE:
        _stock_return(line, business_date)
    document = order.invoice
    CreditNote.objects.create(
        return_record=returned, number=f"CN-{returned.pk:08d}", business_date=business_date,
        total_minor=credit_minor, snapshot={
            "business": document.snapshot["business"], "customer": document.snapshot["customer"],
            "invoice_number": document.number, "order_number": order.number,
            "lines": [{"name": allocation.line.product_name, "sku": allocation.line.sku,
                       "quantity": quantity, "credit_minor": credit_minor}],
        },
    )
    Activity.objects.create(actor=actor, action="return", entity="order", reference=order.number, summary=number)
    Notice.objects.get_or_create(
        key=f"return-{returned.pk}",
        defaults={"message": f"Return recorded for {order.number}.", "url": reverse("order_detail", args=[order.pk])},
    )
    maybe_notify_target(business_date)
    return returned


@transaction.atomic
def post_payment(order_id, *, actor, business_date, direction, amount_minor, method, reference, posting_key, compensates_id=None):
    order = Order.objects.get(pk=order_id)
    _completed(order, business_date)
    if type(amount_minor) is not int or amount_minor < 1 or direction not in Payment.Direction.values or not method.strip():
        raise ValidationError("Enter a positive cash amount, direction and method.")
    if Payment.objects.filter(posting_key=posting_key).exists():
        raise ValidationError("This cash entry was already posted.")
    if order.payments.filter(business_date__gt=business_date).exists():
        raise ValidationError("A newer cash entry already exists.")
    if order.returns.filter(business_date__gt=business_date).exists():
        raise ValidationError("Use a cash entry date on or after the latest recorded return.")
    balance = order_balance(order)
    original = None
    if compensates_id:
        original = order.payments.filter(pk=compensates_id, compensates__isnull=True).first()
        if not original or original.direction == direction or amount_minor != original.amount_minor:
            raise ValidationError("A correction must reverse one original cash entry in full.")
        if order.payments.filter(compensates=original).exists():
            raise ValidationError("This cash entry was already corrected.")
        new_cash = balance.cash + (amount_minor if direction == Payment.Direction.PAYMENT else -amount_minor)
        if new_cash < 0 or (direction == Payment.Direction.PAYMENT and new_cash > balance.invoice):
            raise ValidationError("The correction would create an invalid cash balance.")
        if not reference.strip():
            raise ValidationError("Enter a reference describing the correction.")
    else:
        allowed = balance.due if direction == Payment.Direction.PAYMENT else min(balance.cash, -balance.due)
        if amount_minor > allowed:
            raise ValidationError("The amount exceeds the outstanding payment or refund due.")

    entry = Payment.objects.create(
        order=order, business_date=business_date, amount_minor=amount_minor, direction=direction,
        method=method, reference=reference, posting_key=posting_key, compensates=original,
    )
    Activity.objects.create(actor=actor, action=direction, entity="order", reference=order.number)
    return entry
