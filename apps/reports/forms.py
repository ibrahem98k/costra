from calendar import monthrange
from datetime import date, timedelta

from django import forms

from apps.catalog.models import Category, Product, Variant
from apps.reports.periods import Period, business_today

DATE_INPUT = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
PRESETS = (
    ("today", "Today"), ("week", "This week"), ("month", "This month"),
    ("previous_month", "Last month"), ("year", "This year"), ("custom", "Custom"),
)


def month_period(day):
    return Period(day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1]))


class PeriodForm(forms.Form):
    preset = forms.ChoiceField(label="Period", choices=PRESETS, required=False, initial="month")
    start = forms.DateField(label="From", required=False, widget=DATE_INPUT)
    end = forms.DateField(label="Through", required=False, widget=DATE_INPUT)

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        today = business_today()
        preset = data.get("preset") or "month"
        if preset == "custom":
            start, end = data.get("start"), data.get("end")
            if not start or not end or end < start:
                raise forms.ValidationError("Enter an inclusive date range with the start on or before the end.")
            if start.year < 1900 or end.year > 2100:
                raise forms.ValidationError("Choose dates between 1900 and 2100.")
            period = Period(start, end)
        elif preset == "today":
            period = Period(today, today)
        elif preset == "week":
            first = today - timedelta(days=today.weekday())
            period = Period(first, first + timedelta(days=6))
        elif preset == "year":
            period = Period(date(today.year, 1, 1), date(today.year, 12, 31))
        elif preset == "previous_month":
            period = month_period(today.replace(day=1) - timedelta(days=1))
        else:
            period = month_period(today)
        data["period"] = period
        return data


class ProfitabilityForm(PeriodForm):
    category = forms.ModelChoiceField(queryset=Category.objects.order_by("name"), required=False, empty_label="All categories")
    product = forms.ModelChoiceField(queryset=Product.objects.order_by("name"), required=False, empty_label="All products")
    variant = forms.ModelChoiceField(queryset=Variant.objects.order_by("sku"), required=False, empty_label="All variants")
    grouping = forms.ChoiceField(choices=(("", "Products"), ("variant", "Variants")), required=False)


class ComparisonForm(PeriodForm):
    products = forms.ModelMultipleChoiceField(
        queryset=Product.objects.order_by("name"), widget=forms.CheckboxSelectMultiple,
    )

    def clean_products(self):
        choices = list(self.cleaned_data["products"])
        if not 2 <= len(choices) <= 4:
            raise forms.ValidationError("Select two to four products.")
        return choices


class AmountField(forms.DecimalField):
    def __init__(self, label, **kwargs):
        super().__init__(label=label, min_value=0, decimal_places=2, max_digits=13, **kwargs)


class TargetForm(forms.Form):
    month = forms.DateField(label="Date in target month", widget=DATE_INPUT)
    amount = AmountField("Target operating profit (IQD)")

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount == 0:
            raise forms.ValidationError("Enter a target greater than zero.")
        return amount


class BreakEvenForm(forms.Form):
    price = AmountField("Selling price per unit (IQD)")
    unit_cost = AmountField("Variable cost per unit (IQD)")
    fixed_cost = AmountField("Fixed expenses for this period (IQD)")


class WhatIfForm(forms.Form):
    cost = AmountField("Baseline unit cost (IQD)")
    price = AmountField("Baseline selling price (IQD)")
    units = forms.IntegerField(label="Baseline units", min_value=0, max_value=10_000_000)
    fixed = AmountField("Operating expenses (IQD)")
    variable = AmountField("Variable selling cost per unit (IQD)", initial=0)
    change = forms.DecimalField(label="Production cost change (%)", min_value=-100, max_value=10000, initial=0)
    new_price = AmountField("Scenario selling price (IQD)")
    new_units = forms.IntegerField(label="Scenario units", min_value=0, max_value=10_000_000)
