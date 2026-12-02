from decimal import Decimal
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.listing import cell, iqd, listing
from apps.finance.models import Expense, ExpenseCategory
from apps.finance.services import post_expense, reverse_expense
from apps.inventory.forms import VoidPurchaseForm
from apps.reports.periods import business_today
from apps.reports.forms import PeriodForm
from apps.reports.financials import period_totals
from apps.sales.forms import DATE_INPUT


class ExpenseForm(forms.ModelForm):
    amount = forms.DecimalField(label="Amount (IQD)", min_value=Decimal("0.01"), max_digits=13, decimal_places=2)

    class Meta:
        model = Expense
        fields = ("reference", "category", "classification", "amount", "business_date", "description", "notes")
        widgets = {"business_date": DATE_INPUT, "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = ExpenseCategory.objects.filter(active=True).order_by("name")
        if self.instance.pk:
            self.initial["amount"] = iqd(self.instance.amount_minor).replace(" IQD", "").replace(",", "")

    def save(self, commit=True):
        self.instance.amount_minor = int(self.cleaned_data["amount"] * 100)
        return super().save(commit)


class ExpenseCategoryForm(forms.ModelForm):
    class Meta:
        model = ExpenseCategory
        fields = ("name", "active")


def status(expense):
    if not expense.posted_at:
        return "Draft"
    return "Reversed" if hasattr(expense, "reversal") else "Posted"


def expenses(request):
    items = Expense.objects.select_related("category", "reversal").order_by("-business_date", "-pk")
    form = PeriodForm(request.GET if "preset" in request.GET else None)
    period = form.cleaned_data["period"] if form.is_bound and form.is_valid() else None
    if period:
        dates = (period.start, period.end)
        items = items.filter(Q(business_date__range=dates) | Q(reversal__business_date__range=dates))
    elif form.is_bound:
        items = items.none()
    q = request.GET.get("q", "").strip()
    if q:
        items = items.filter(Q(reference__icontains=q) | Q(description__icontains=q))
    state = request.GET.get("status", "")
    predicates = {
        "draft": Q(posted_at__isnull=True), "posted": Q(posted_at__isnull=False, reversal__isnull=True),
        "reversed": Q(reversal__isnull=False),
    }
    if state in predicates:
        items = items.filter(predicates[state])
    return listing(
        request, title="Expenses", section="expenses", objects=items,
        headings=("Reference", "Description", "Category", "Date", "Amount", "Status"),
        row=lambda item: (
            cell(item.reference, reverse("expense_detail", args=[item.pk])), cell(item.description),
            cell(item.category.name), cell(item.business_date.isoformat()),
            cell(iqd(item.amount_minor), numeric=True), cell(status(item)),
        ),
        actions=(("New expense", reverse("expense_new")), ("Categories", reverse("expense_categories"))),
        period_form=form, period=period,
        totals=(("Net posted expenses for the business in this period", iqd(period_totals(period).expenses)),)
        if period else (),
        filters=(
            ("q", "Reference or description", q, None),
            ("status", "Status", state, (("", "All statuses"), ("draft", "Draft"), ("posted", "Posted"), ("reversed", "Reversed"))),
        ),
    )


@transaction.atomic
def expense_form(request, pk=None):
    expense = get_object_or_404(Expense, pk=pk, posted_at__isnull=True) if pk else None
    initial = {"reference": f"EXP-{uuid4().hex[:8].upper()}", "business_date": business_today()} if not pk else None
    form = ExpenseForm(request.POST if request.method == "POST" else None, instance=expense, initial=initial)
    if request.method == "POST" and form.is_valid():
        return redirect("expense_detail", pk=form.save().pk)
    return render(request, "core/record_form.html", {
        "form": form, "title": "Edit expense" if pk else "New expense",
        "section": "expenses", "back": reverse("expenses"), "submit": "Save draft",
    })


def expense_detail(request, pk, reversal_form=None):
    expense = get_object_or_404(Expense.objects.select_related("category", "reversal"), pk=pk)
    return render(request, "finance/expense.html", {
        "section": "expenses", "expense": expense, "status": status(expense),
        "amount": iqd(expense.amount_minor), "reversal_form": reversal_form or VoidPurchaseForm(
            initial={"business_date": business_today()},
        ),
    })


@require_POST
def expense_action(request, pk, action):
    expense = get_object_or_404(Expense, pk=pk)
    if action == "reverse":
        form = VoidPurchaseForm(request.POST)
        if form.is_valid():
            try:
                reverse_expense(expense.pk, actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Expense reversed.")
                return redirect("expense_detail", pk=pk)
        return expense_detail(request, pk, reversal_form=form)
    if action == "delete":
        with transaction.atomic():
            get_object_or_404(Expense, pk=pk, posted_at__isnull=True).delete()
        return redirect("expenses")
    if action == "post":
        try:
            post_expense(expense.pk, actor=request.user)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, "Expense posted.")
    return redirect("expense_detail", pk=pk)


def categories(request):
    return listing(
        request, title="Expense categories", section="expenses", objects=ExpenseCategory.objects.order_by("name"),
        headings=("Name", "Status"),
        row=lambda item: (cell(item.name, reverse("expense_category_edit", args=[item.pk])),
                          cell("Active" if item.active else "Archived")),
        actions=(("New category", reverse("expense_category_new")), ("Expenses", reverse("expenses"))),
    )


def category_form(request, pk=None):
    category = get_object_or_404(ExpenseCategory, pk=pk) if pk else None
    form = ExpenseCategoryForm(request.POST if request.method == "POST" else None, instance=category)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("expense_categories")
    return render(request, "core/record_form.html", {
        "form": form, "title": "Edit expense category" if pk else "New expense category",
        "section": "expenses", "back": reverse("expense_categories"),
    })
