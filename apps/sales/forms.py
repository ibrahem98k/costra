from decimal import Decimal

from django import forms
from apps.core.listing import iqd
from apps.finance.amounts import money

from apps.catalog.models import Variant
from apps.production.models import Batch
from apps.reports.periods import business_today
from apps.sales.models import Customer, Order, OrderLine, Payment, ReturnLine

DATE_INPUT = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ("name", "contact", "address", "notes", "active")


class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ("number", "customer", "business_date", "notes")
        widgets = {"business_date": DATE_INPUT, "notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer"].queryset = Customer.objects.filter(active=True).order_by("name", "pk")
        self.fields["customer"].empty_label = "Walk-in customer"


class LineForm(forms.ModelForm):
    price = forms.DecimalField(label="Unit price (IQD)", min_value=0, max_digits=13, decimal_places=2)
    discount = forms.DecimalField(label="Total line discount (IQD)", min_value=0, max_digits=13, decimal_places=2, initial=0)
    quantity = forms.IntegerField(min_value=1, max_value=10_000_000)

    class Meta:
        model = OrderLine
        fields = ("variant", "quantity", "price", "discount")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["variant"].queryset = Variant.objects.filter(
            active=True, product__active=True, product__category__active=True,
        ).order_by("sku")

    def clean(self):
        data = super().clean()
        if {"price", "discount", "quantity"} <= data.keys():
            if data["discount"] > data["price"] * data["quantity"]:
                self.add_error("discount", "The discount cannot exceed the line price.")
        return data

    def save(self, commit=True):
        self.instance.price_minor = int(self.cleaned_data["price"] * 100)
        self.instance.discount_minor = int(self.cleaned_data["discount"] * 100)
        return super().save(commit)


class BatchChoice(forms.ModelChoiceField):
    def label_from_instance(self, batch):
        cost = int(money(Decimal(batch.total_cost_minor) / batch.sellable_units / 100) * 100)
        return f"{batch.code} · {batch.business_date} · {batch.on_hand - batch.reserved} available · {iqd(cost)} historical unit cost"


class AllocationForm(forms.Form):
    batch = BatchChoice(queryset=Batch.objects.none())
    quantity = forms.IntegerField(min_value=1, max_value=10_000_000)

    def __init__(self, *args, line, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["batch"].queryset = Batch.objects.filter(
            variant=line.variant, status=Batch.Status.COMPLETED, sellable_units__gt=0,
        ).order_by("business_date", "pk")
        self.line = line

    def clean(self):
        data = super().clean()
        batch, quantity = data.get("batch"), data.get("quantity")
        if batch and quantity is not None:
            others = sum(self.line.allocations.filter(retired=False).exclude(batch=batch).values_list("quantity", flat=True))
            if quantity + others > self.line.quantity:
                self.add_error("quantity", "The allocations would exceed the line quantity.")
        return data


class EffectiveDateForm(forms.Form):
    business_date = forms.DateField(label="Effective date", widget=DATE_INPUT, initial=business_today)


class ReturnForm(EffectiveDateForm):
    quantity = forms.IntegerField(min_value=1)
    condition = forms.ChoiceField(choices=ReturnLine.Condition.choices)
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))
    posting_key = forms.UUIDField(widget=forms.HiddenInput)


class PaymentForm(EffectiveDateForm):
    direction = forms.ChoiceField(choices=Payment.Direction.choices)
    amount = forms.DecimalField(label="Amount (IQD)", min_value=Decimal("0.01"), max_digits=13, decimal_places=2)
    method = forms.CharField(max_length=60, initial="Cash")
    reference = forms.CharField(max_length=120, required=False)
    compensates = forms.ModelChoiceField(queryset=Payment.objects.none(), required=False, label="Correct original entry")
    posting_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["compensates"].queryset = order.payments.filter(
            compensates__isnull=True, payment__isnull=True,
        ).order_by("-business_date", "-pk")
