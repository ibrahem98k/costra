from decimal import Decimal, ROUND_CEILING

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse

from apps.core.listing import iqd
from apps.core.models import BusinessProfile
from apps.finance.amounts import margin_percent, money
from apps.finance.models import ProfitTarget
from apps.reports.financials import inventory_value, outstanding_for_sales, period_totals, product_totals, trend
from apps.reports.forms import BreakEvenForm, ComparisonForm, PeriodForm, ProfitabilityForm, TargetForm, WhatIfForm, month_period
from apps.reports.periods import business_today
from apps.sales.models import Order

TABS = (
    ("Profit analysis", "profit_analysis"), ("Sales analysis", "sales_analysis"),
    ("Cost breakdown", "cost_breakdown"), ("Product profitability", "product_profitability"),
    ("Break-even", "break_even"), ("What-if", "what_if"),
    ("Financial reports", "reports_index"),
)


def tabs():
    return [(label, reverse(name)) for label, name in TABS]


def percent(value):
    return f"{value}%" if value is not None else "N/A"


def display(amount):
    return iqd(int(money(amount) * 100))


def get_period(request, form_class=PeriodForm):
    form = form_class(request.GET or None)
    if form.is_bound:
        return form, form.cleaned_data["period"] if form.is_valid() else None
    return form, month_period(business_today())


def profit_rows(totals):
    return (
        ("Net revenue", iqd(totals.revenue)), ("COGS", iqd(totals.cogs)),
        ("Gross profit", iqd(totals.gross_profit)), ("Operating expenses", iqd(totals.expenses)),
        ("Production losses", iqd(totals.production_loss)), ("Damaged return losses", iqd(totals.return_loss)),
        ("Operating profit", iqd(totals.operating_profit)),
        ("Gross margin", percent(totals.gross_margin)), ("Operating margin", percent(totals.operating_margin)),
    )


def trend_rows(period):
    return [
        (label, iqd(item.revenue), iqd(item.cogs), iqd(item.expenses), iqd(item.operating_profit))
        for label, item in trend(period)
    ]


def trend_data(rows):
    return {
        "labels": [row[0] for row in rows],
        "datasets": [
            {"label": name, "data": [row[index].replace(" IQD", "").replace(",", "") for row in rows]}
            for index, name in ((1, "Net revenue"), (2, "COGS"), (3, "Operating expenses"), (4, "Operating profit"))
        ],
    }


def target_context():
    month = month_period(business_today())
    period = month.start
    target = ProfitTarget.objects.filter(month=period).first()
    if not target:
        return {"label": period.strftime("%B %Y"), "amount": None}
    actual = period_totals(month).operating_profit
    progress = money(Decimal(actual) * 100 / target.amount_minor)
    return {
        "label": period.strftime("%B %Y"), "amount": iqd(target.amount_minor), "actual": iqd(actual),
        "progress": percent(progress), "bar": str(max(0, min(100, progress))),
        "remaining": iqd(max(0, target.amount_minor - actual)),
    }


def dashboard_financials(request):
    form, period = get_period(request)
    raw, finished = inventory_value()
    context = {
        "period_form": form, "period": period, "stock_value": iqd(raw + finished), "target": target_context(),
    }
    if not period:
        return context
    totals = period_totals(period)
    rows = trend_rows(period)
    products = product_totals(period)
    context.update(
        financials=profit_rows(totals), trend_rows=rows, trend_chart=trend_data(rows),
        sales_details=(("Net units sold", totals.units), ("Completed orders", totals.order_count),
                       ("Payments received", iqd(totals.cash_received)), ("Cash refunded", iqd(totals.cash_refunded))),
        cost_rows=component_rows(totals),
        recent_orders=Order.objects.filter(
            completed_date__range=(period.start, period.end), status=Order.Status.COMPLETED,
        ).select_related("customer").order_by("-completed_date", "-pk")[:5],
        profit_leaders=[
            (product, iqd(item.gross_profit)) for product, item in
            sorted(products.items(), key=lambda pair: (-pair[1].gross_profit, pair[0].name))[:5]
        ],
        unit_leaders=[
            (product, item.units) for product, item in
            sorted(products.items(), key=lambda pair: (-pair[1].units, pair[0].name))[:5]
        ],
    )
    return context


def analysis(request, title, note="", form_class=PeriodForm, build=None):
    form, period = get_period(request, form_class)
    context = {"section": "reports", "title": title, "note": note, "tabs": tabs(), "period_form": form, "period": period}
    if period and build:
        context.update(build(period, form.cleaned_data if form.is_bound else {}))
    return render(request, "reports/analysis.html", context)


def profit_analysis(request):
    def build(period, options):
        totals = period_totals(period)
        prior = period_totals(period.previous())
        rows = trend_rows(period)
        return {
            "metrics": profit_rows(totals), "trend_rows": rows, "trend_chart": trend_data(rows),
            "comparison": iqd(totals.operating_profit - prior.operating_profit),
            "prior_period": period.previous(), "prior_profit": iqd(prior.operating_profit),
        }

    return analysis(request, "Profit analysis", "Business-wide totals use posted effective dates.", build=build)


def sales_analysis(request):
    def build(period, options):
        totals = period_totals(period)
        average = display(
            Decimal(totals.gross_sales - totals.discounts) / 100 / totals.order_count
        ) if totals.order_count else "N/A"
        outstanding, refunds_due = outstanding_for_sales(period)
        rows = trend_rows(period)
        products = product_totals(period)
        categories = {}
        for product, results in products.items():
            name = product.category.name
            categories[name] = categories.get(name, 0) + results.revenue
        return {"metrics": (
            ("Gross sales", iqd(totals.gross_sales)), ("Line discounts", iqd(totals.discounts)),
            ("Return credits", iqd(totals.credits)), ("Net revenue", iqd(totals.revenue)),
            ("Sold units", totals.sold_units), ("Returned units", totals.returned_units), ("Net units", totals.units),
            ("Completed orders", totals.order_count), ("Average completed order before later returns", average),
            ("Payments received", iqd(totals.cash_received)), ("Cash refunded", iqd(totals.cash_refunded)),
            ("Current outstanding on orders completed in this period", iqd(outstanding)),
            ("Current refunds due on those orders", iqd(refunds_due)),
        ), "trend_rows": rows, "trend_chart": trend_data(rows),
            "category_sales": [(name, iqd(value)) for name, value in sorted(categories.items())],
            "best_sellers": [(product, result.units) for product, result in
                             sorted(products.items(), key=lambda pair: (-pair[1].units, pair[0].pk))[:5]],
        }

    return analysis(request, "Sales analysis", build=build)


def component_rows(totals):
    return [(name.title(), iqd(totals.components[name])) for name in ("materials", "printing", "packaging", "labor", "other")]


def cost_breakdown(request):
    return analysis(request, "Cost breakdown", "Posted batch costs for sold units, net of returns.",
                    build=lambda period, opts: {"metrics": component_rows(period_totals(period))})


def product_rows(grouped):
    return [
        (name, iqd(totals.revenue), iqd(totals.cogs), iqd(totals.gross_profit), percent(totals.gross_margin),
         totals.units, display(Decimal(totals.cogs) / 100 / totals.units) if totals.units > 0 and totals.cogs >= 0 else "N/A")
        for name, totals in sorted(grouped.items(), key=lambda item: (-item[1].gross_profit, str(item[0])))
    ]


def product_profitability(request):
    def build(period, options):
        chosen = [options["product"]] if options.get("product") else None
        grouped = product_totals(
            period, products=chosen, category=options.get("category"), variant=options.get("variant"),
            compound=options.get("grouping") == "variant",
        )
        return {"products": product_rows(grouped), "product_table": True, "compare": True}

    return analysis(request, "Product profitability", "Product figures show gross profit. Operating overhead is reported at business level.",
                    form_class=ProfitabilityForm, build=build)


def compare_products(request):
    form, period = get_period(request, ComparisonForm)
    selected = form.cleaned_data["products"] if period and form.is_bound else []
    products = product_rows(product_totals(period, products=selected)) if selected else []
    estimates = []
    for product in selected:
        for variant in product.variants.filter(active=True).prefetch_related("recipe__material"):
            recipe = list(variant.recipe.all())
            available = recipe and all(line.material.stock_microunits for line in recipe)
            estimate = sum(
                Decimal(line.material.value_minor) * line.microunits_per_item / line.material.stock_microunits / 100
                for line in recipe
            ) if available else None
            estimates.append((product.name, variant.sku, display(estimate) if estimate is not None else "N/A"))
    return render(request, "reports/analysis.html", {
        "section": "reports", "title": "Compare products", "tabs": tabs(),
        "period_form": form, "period": period if form.is_bound else None,
        "products": products, "product_table": bool(products), "estimates": estimates,
    })


def scenario_page(request, form_class, title, compute):
    profile = BusinessProfile.objects.first()
    defaults = profile.calculator_defaults if profile else {}
    initial = (
        {"fixed_cost": defaults.get("default_fixed")} if form_class == BreakEvenForm else
        {"fixed": defaults.get("default_fixed"), "variable": defaults.get("default_variable", 0)}
    )
    form = form_class(request.POST if request.method == "POST" else None, initial=initial)
    result, chart = compute(form.cleaned_data) if form.is_bound and form.is_valid() else ((), None)
    return render(request, "production/calculator.html", {
        "section": "reports", "title": title, "tabs": tabs(), "form": form, "result": result, "scenario_chart": chart,
    })


def break_even(request):
    def compute(data):
        contribution = data["price"] - data["unit_cost"]
        fixed = data["fixed_cost"]
        result = [("Contribution per unit", display(contribution))]
        size = 100
        if contribution > 0:
            units = int((fixed / contribution).to_integral_value(rounding=ROUND_CEILING))
            size = max(10, units * 2)
            result += [("Break-even units", f"{units:,}"), ("Break-even revenue", display(units * data["price"]))]
        elif contribution == 0 and fixed == 0:
            result.append(("Break-even", "Revenue equals total costs at every volume."))
        else:
            result.append(("Break-even", "No positive sales volume covers these costs."))
        steps = sorted({size * index // 10 for index in range(11)})
        chart = {"labels": steps, "datasets": [
            {"label": "Revenue", "data": [str(data["price"] * units) for units in steps]},
            {"label": "Total costs", "data": [str(fixed + data["unit_cost"] * units) for units in steps]},
        ], "unitLabel": "Units"}
        return result, chart

    return scenario_page(request, BreakEvenForm, "Break-even analysis", compute)


def what_if(request):
    def compute(data):
        def model(unit_cost, price, units):
            revenue = price * units
            cost = unit_cost * units
            profit = revenue - cost
            operating = profit - data["fixed"] - data["variable"] * units
            return revenue, cost, profit, operating

        hypothetical_cost = data["cost"] * (1 + data["change"] / 100)
        base = model(data["cost"], data["price"], data["units"])
        scenario = model(hypothetical_cost, data["new_price"], data["new_units"])
        result = []
        for name, baseline, changed in zip(("Revenue", "COGS", "Gross profit", "Operating profit"), base, scenario):
            result.extend(((f"Baseline {name.lower()}", display(baseline)),
                           (f"Scenario {name.lower()}", display(changed)), (f"Change in {name.lower()}", display(changed - baseline))))
        for label, values in (("Baseline", base), ("Scenario", scenario)):
            result.extend(((f"{label} gross margin", percent(margin_percent(values[2], values[0]))),
                           (f"{label} operating margin", percent(margin_percent(values[3], values[0])))))
        return result, {
            "kind": "bar", "labels": ["Revenue", "COGS", "Gross profit", "Operating profit"],
            "datasets": [{"label": label, "data": [str(value) for value in values]}
                         for label, values in (("Baseline", base), ("Scenario", scenario))],
        }

    return scenario_page(request, WhatIfForm, "What-if analysis", compute)


def edit_target(request):
    from datetime import date
    from apps.reports.targets import maybe_notify_target

    current = month_period(business_today()).start
    if requested := request.GET.get("month"):
        try:
            current = date.fromisoformat(requested).replace(day=1)
        except ValueError:
            pass
    target = ProfitTarget.objects.filter(month=current).first()
    form = TargetForm(
        request.POST if request.method == "POST" else None,
        initial={"month": current, "amount": Decimal(target.amount_minor) / 100 if target else None},
    )
    if form.is_bound and form.is_valid():
        month = form.cleaned_data["month"].replace(day=1)
        ProfitTarget.objects.update_or_create(
            month=month, defaults={"amount_minor": int(form.cleaned_data["amount"] * 100)},
        )
        maybe_notify_target(month)
        messages.success(request, "Monthly target saved.")
        return redirect("workspace")
    return render(request, "core/record_form.html", {
        "section": "reports", "title": "Monthly profit target", "form": form, "back": reverse("workspace"),
        "form_note": "Choose any date within the target month. Dashboard progress uses the current month.",
    })
