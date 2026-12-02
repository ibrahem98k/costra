from uuid import uuid4
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.listing import cell, iqd, listing
from apps.finance.amounts import issue_value
from apps.reports.periods import business_today
from apps.sales.forms import AllocationForm, CustomerForm, EffectiveDateForm, LineForm, OrderForm, PaymentForm, ReturnForm
from apps.sales.models import Allocation, Customer, Invoice, Order, OrderLine, Return, ReturnLine
from apps.sales.services import cancel_order, complete_order, confirm_order, release_order
from apps.sales.settlement import order_balance, post_payment, post_return


def sales_tabs():
    return (
        ("Orders", reverse("orders")), ("Customers", reverse("customers")),
        ("Returns", reverse("returns_list")), ("Invoices", reverse("invoices_list")),
    )


def returns_list(request):
    items = Return.objects.select_related("order", "credit_note").order_by("-business_date", "-pk")
    return listing(
        request, title="Returns", section="sales", objects=items, tabs=sales_tabs(),
        headings=("Return reference", "Date", "Order", "Credit note", "Credit amount"),
        row=lambda item: (
            cell(item.number), cell(item.business_date.isoformat()),
            cell(item.order.number, reverse("order_detail", args=[item.order_id])),
            cell(item.credit_note.number, reverse("credit_document", args=[item.pk, "print"])),
            cell(iqd(item.credit_note.total_minor), numeric=True),
        ),
    )


def invoices_list(request):
    items = Invoice.objects.select_related("order").order_by("-business_date", "-pk")
    return listing(
        request, title="Invoices", section="sales", objects=items, tabs=sales_tabs(),
        headings=("Invoice", "Date", "Order", "Original total"),
        row=lambda item: (
            cell(item.number, reverse("invoice_document", args=[item.order_id, "print"])),
            cell(item.business_date.isoformat()),
            cell(item.order.number, reverse("order_detail", args=[item.order_id])),
            cell(iqd(item.total_minor), numeric=True),
        ),
    )


def orders(request):
    items = Order.objects.select_related("customer").order_by("-business_date", "-pk")
    search = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    customer = request.GET.get("customer", "")
    if search:
        items = items.filter(Q(number__icontains=search) | Q(customer__name__icontains=search))
    if status in Order.Status.values:
        items = items.filter(status=status)
    if customer.isdecimal() and len(customer) < 18:
        items = items.filter(customer_id=int(customer))
    return listing(
        request, title="Orders", section="sales", objects=items, tabs=sales_tabs(),
        headings=("Order", "Customer", "Order date", "Status"),
        row=lambda order: (
            cell(order.number, reverse("order_detail", args=[order.pk])),
            cell(order.customer.name if order.customer else "Walk-in customer"),
            cell(order.business_date.isoformat()), cell(order.get_status_display()),
        ),
        actions=(("New order", reverse("order_new")),),
        filters=(("q", "Order or customer", search, None),
                 ("customer", "Customer", customer, [("", "All customers")] + [
                     (str(item.pk), item.name) for item in Customer.objects.order_by("name", "pk")
                 ]),
                 ("status", "Status", status, [("", "All statuses")] + list(Order.Status.choices))),
    )


def record(request, form, title, back, **extra):
    return render(request, "core/record_form.html", {
        "form": form, "title": title, "section": "sales", "back": back, **extra,
    })


@transaction.atomic
def order_form(request, pk=None):
    order = get_object_or_404(Order, pk=pk, status=Order.Status.PENDING) if pk else None
    form = OrderForm(
        request.POST if request.method == "POST" else None, instance=order,
        initial={"number": f"SO-{uuid4().hex[:10].upper()}", "business_date": business_today()} if not pk else None,
    )
    if request.method == "POST" and form.is_valid():
        order = form.save()
        return redirect("order_detail", pk=order.pk)
    return record(request, form, "Edit order" if pk else "New order",
                  reverse("order_detail", args=[pk]) if pk else reverse("orders"))


def order_detail(request, pk, action_form=None):
    order = get_object_or_404(Order.objects.select_related("customer"), pk=pk)
    lines = order.lines.filter(retired=False).select_related("variant__product")
    rows = []
    subtotal = discount = cost = 0
    cost_known = bool(lines)
    for line in lines:
        allocations = list(line.allocations.filter(retired=False).select_related("batch").order_by("pk"))
        subtotal += line.quantity * line.price_minor
        discount += line.discount_minor
        if sum(item.quantity for item in allocations) != line.quantity:
            cost_known = False
        for item in allocations:
            if item.cost_minor is not None:
                cost += item.cost_minor
            elif item.quantity <= item.batch.on_hand:
                cost += int(issue_value(
                    Decimal(item.batch.stock_value_minor) / 100, Decimal(item.batch.on_hand), Decimal(item.quantity),
                ) * 100)
            else:
                cost_known = False
        rows.append((line, iqd(line.price_minor), iqd(line.discount_minor), [
            (allocation, iqd(allocation.cost_minor)) for allocation in allocations
        ]))
    cash_rows, returns, totals, fulfilment = [], [], (), order.get_status_display()
    payment_state = ""
    if order.status == Order.Status.COMPLETED:
        balance = order_balance(order)
        returns = list(ReturnLine.objects.filter(return_record__order=order).select_related(
            "return_record__credit_note", "allocation__line",
        ).order_by("-return_record__business_date", "-pk"))
        returned = sum(line.quantity for line in returns)
        if returned:
            fulfilment = "Returned" if returned == sum(line.quantity for line in lines) else "Partially returned"
        totals = (
            ("Invoice", iqd(balance.invoice)), ("Credits", iqd(balance.credits)), ("Net cash", iqd(balance.cash)),
            ("Refund due" if balance.due < 0 else "Amount due", iqd(abs(balance.due))),
        )
        cash_rows = [(entry, iqd(entry.amount_minor)) for entry in order.payments.order_by("-business_date", "-pk")]
        if balance.due < 0:
            payment_state = "Refund due"
        elif balance.due > 0:
            payment_state = "Partially paid" if balance.cash else "Unpaid"
        elif any(entry.direction == "refund" and entry.compensates_id is None for entry, _ in cash_rows):
            payment_state = "Partially refunded" if balance.cash else "Refunded"
        else:
            payment_state = "Paid" if balance.cash else "Settled"
    return render(request, "sales/order.html", {
        "section": "sales", "order": order, "rows": rows, "action_form": action_form or EffectiveDateForm(),
        "totals": totals, "returns": [(line, iqd(line.credit_minor)) for line in returns],
        "cash_rows": cash_rows, "fulfilment": fulfilment,
        "payment_state": payment_state,
        "summary": (
            ("Subtotal", iqd(subtotal)), ("Line discounts", iqd(discount)),
            ("Original order total", iqd(subtotal - discount)),
            ("Posted COGS" if totals else "Estimated COGS", iqd(cost if cost_known else None)),
            ("Original gross profit" if totals else "Estimated gross profit",
             iqd(subtotal - discount - cost if cost_known else None)),
        ),
    })


@transaction.atomic
def line_form(request, pk, line_pk=None):
    order = get_object_or_404(Order, pk=pk, status=Order.Status.PENDING)
    current = get_object_or_404(OrderLine, pk=line_pk, order=order, retired=False) if line_pk else None
    initial = ({
        "variant": current.variant_id, "quantity": current.quantity,
        "price": iqd(current.price_minor).replace(" IQD", "").replace(",", ""),
        "discount": iqd(current.discount_minor).replace(" IQD", "").replace(",", ""),
    } if current else None)
    form = LineForm(request.POST if request.method == "POST" else None, initial=initial)
    if request.method == "POST" and form.is_valid():
        if current:
            current.retired = True
            current.save(update_fields=["retired", "updated_at"])
        line = form.save(commit=False)
        line.order = order
        line.save()
        return redirect("allocation_form", pk=pk, line_pk=line.pk)
    return record(request, form, "Replace order line" if current else "Add order line",
                  reverse("order_detail", args=[pk]),
                  form_note="Choose a variant, then select its production batches on the next screen.")


@transaction.atomic
def allocation_form(request, pk, line_pk):
    line = get_object_or_404(OrderLine, pk=line_pk, order_id=pk, order__status=Order.Status.PENDING, retired=False)
    form = AllocationForm(request.POST if request.method == "POST" else None, line=line)
    if request.method == "POST" and form.is_valid():
        batch = form.cleaned_data["batch"]
        Allocation.objects.filter(line=line, batch=batch, retired=False).update(retired=True)
        Allocation.objects.create(line=line, **form.cleaned_data)
        return redirect("order_detail", pk=pk)
    return record(request, form, f"Allocate {line.variant.sku}", reverse("order_detail", args=[pk]),
                  form_note="Choose the batch manually. Saving the same batch again replaces its draft quantity.")


@require_POST
@transaction.atomic
def remove_line(request, pk, line_pk):
    line = get_object_or_404(OrderLine, pk=line_pk, order_id=pk, order__status=Order.Status.PENDING, retired=False)
    line.retired = True
    line.save(update_fields=["retired", "updated_at"])
    return redirect("order_detail", pk=pk)


@require_POST
@transaction.atomic
def remove_allocation(request, pk, allocation_pk):
    item = get_object_or_404(
        Allocation, pk=allocation_pk, line__order_id=pk, line__order__status=Order.Status.PENDING,
        line__retired=False, retired=False,
    )
    item.retired = True
    item.save(update_fields=["retired", "updated_at"])
    return redirect("order_detail", pk=pk)


@require_POST
def order_action(request, pk):
    functions = {"confirm": confirm_order, "release": release_order, "complete": complete_order, "cancel": cancel_order}
    action = functions.get(request.POST.get("action"))
    if not action:
        raise Http404
    get_object_or_404(Order, pk=pk)
    form = EffectiveDateForm(request.POST)
    if form.is_valid():
        try:
            action(pk, actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Order updated.")
            return redirect("order_detail", pk=pk)
    return order_detail(request, pk, action_form=form)


def return_form(request, pk, allocation_pk):
    allocation = get_object_or_404(Allocation, pk=allocation_pk, line__order_id=pk, cost_minor__isnull=False)
    form = ReturnForm(request.POST if request.method == "POST" else None, initial={"posting_key": uuid4()})
    if request.method == "POST" and form.is_valid():
        try:
            post_return(pk, allocation_id=allocation.pk, actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Return and credit recorded.")
            return redirect("order_detail", pk=pk)
    return record(request, form, f"Return from batch {allocation.batch.code}", reverse("order_detail", args=[pk]),
                  form_note="A return credits the order. Record any cash refund as a separate action.")


def payment_form(request, pk):
    order = get_object_or_404(Order, pk=pk, status=Order.Status.COMPLETED)
    form = PaymentForm(request.POST if request.method == "POST" else None, order=order, initial={"posting_key": uuid4()})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data.copy()
        correction = data.pop("compensates")
        data["amount_minor"] = int(data.pop("amount") * 100)
        try:
            post_payment(pk, actor=request.user, compensates_id=correction.pk if correction else None, **data)
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Cash entry recorded.")
            return redirect("order_detail", pk=pk)
    return record(request, form, "Record payment or refund", reverse("order_detail", args=[pk]))


def customers(request):
    search = request.GET.get("q", "").strip()
    items = Customer.objects.filter(name__icontains=search).order_by("name", "pk")
    return listing(
        request, title="Customers", section="sales", objects=items, tabs=sales_tabs(),
        headings=("Customer", "Contact", "Status", "Order history"),
        row=lambda obj: (cell(obj.name, reverse("customer_edit", args=[obj.pk])),
                         cell(obj.contact or "—"), cell("Active" if obj.active else "Archived"),
                         cell("View orders", f"{reverse('orders')}?customer={obj.pk}")),
        actions=(("New customer", reverse("customer_new")),),
        filters=(("q", "Customer name", search, None),),
    )


def customer_form(request, pk=None):
    customer = get_object_or_404(Customer, pk=pk) if pk else None
    form = CustomerForm(request.POST if request.method == "POST" else None, instance=customer)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("customers")
    return record(request, form, "Edit customer" if pk else "New customer", reverse("customers"))
