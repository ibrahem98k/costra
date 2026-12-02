from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from apps.core.models import BusinessProfile
from apps.finance.models import Expense, ExpenseReversal
from apps.inventory.models import Material, Purchase
from apps.production.models import Batch
from apps.reports.documents import Document, amount, display, pdf_file, xlsx_file
from apps.reports.financials import inventory_value, period_totals, product_totals
from apps.reports.views import get_period, percent, tabs

REPORTS = {
    "profit-loss": "Profit & Loss",
    "sales": "Sales",
    "production-cost": "Production Cost",
    "inventory": "Inventory Valuation",
    "product-profitability": "Product Profitability",
    "expenses": "Operating Expenses",
    "purchases": "Purchases",
}


def table(key, period):
    days = (period.start, period.end) if period else None
    if key in ("profit-loss", "sales"):
        totals = period_totals(period)
        values = [
            ("Gross sales", amount(totals.gross_sales)), ("Discounts", amount(totals.discounts)),
            ("Return credits", amount(totals.credits)), ("Net revenue", amount(totals.revenue)),
        ]
        if key == "profit-loss":
            values.extend([
                ("COGS", amount(totals.cogs)), ("Gross profit", amount(totals.gross_profit)),
                ("Operating expenses", amount(totals.expenses)), ("Production losses", amount(totals.production_loss)),
                ("Damaged return losses", amount(totals.return_loss)), ("Operating profit", amount(totals.operating_profit)),
                ("Gross margin", percent(totals.gross_margin)), ("Operating margin", percent(totals.operating_margin)),
            ])
        else:
            values.extend([
                ("Completed orders", totals.order_count), ("Sold units", totals.sold_units),
                ("Returned units", totals.returned_units), ("Net units", totals.units),
                ("Payments received", amount(totals.cash_received)), ("Cash refunded", amount(totals.cash_refunded)),
            ])
        return ("Metric", "Value"), values

    if key == "production-cost":
        rows = [
            (batch.business_date, batch.code, batch.variant.sku, batch.sellable_units, amount(batch.total_cost_minor))
            for batch in Batch.objects.filter(status__in=(Batch.Status.COMPLETED, Batch.Status.VOID), business_date__range=days)
            .select_related("variant").order_by("business_date", "pk")
        ]
        return ("Production date", "Batch", "Variant", "Sellable units", "Original cost"), rows + [
            ("", "Total original cost", "", sum(row[3] for row in rows), sum((row[4] for row in rows), amount(0))),
        ]

    if key == "inventory":
        raw, finished = inventory_value()
        rows = [
            ("Raw material", material.sku, material.name, str(amount(material.stock_microunits) / 10000) + " " + material.base_unit,
             amount(material.value_minor))
            for material in Material.objects.order_by("sku")
        ]
        rows.extend(
            ("Finished batch", batch.code, batch.variant.sku, batch.on_hand, amount(batch.stock_value_minor))
            for batch in Batch.objects.filter(status=Batch.Status.COMPLETED).select_related("variant").order_by("code")
        )
        return ("Type", "Reference", "Item", "On hand", "Value"), rows + [
            ("Total", "", "", "", amount(raw + finished)),
        ]

    if key == "product-profitability":
        grouped = product_totals(period)
        rows = [(p.sku, p.name, t.units, amount(t.revenue), amount(t.cogs), amount(t.gross_profit))
                for p, t in sorted(grouped.items(), key=lambda item: (-item[1].gross_profit, item[0].sku))]
        return ("SKU", "Product", "Net units", "Net revenue", "COGS", "Gross profit"), rows + [
            ("", "Total", *(sum((row[i] for row in rows), 0 if i == 2 else amount(0)) for i in range(2, 6))),
        ]

    if key == "expenses":
        rows = [
            (entry.business_date, entry.reference, entry.category.name, entry.description, amount(entry.amount_minor))
            for entry in Expense.objects.filter(posted_at__isnull=False, business_date__range=days).select_related("category")
        ] + [
            (entry.business_date, entry.expense.reference, entry.expense.category.name, "Reversal", amount(-entry.expense.amount_minor))
            for entry in ExpenseReversal.objects.filter(business_date__range=days).select_related("expense__category")
        ]
        return ("Date", "Reference", "Category", "Description", "Posted amount"), sorted(rows) + [
            ("", "Net expenses", "", "", sum((row[4] for row in rows), amount(0))),
        ]

    receipts = Purchase.objects.exclude(status=Purchase.Status.DRAFT).filter(business_date__range=days)
    rows = [
        (obj.business_date, obj.reference, obj.supplier.name, obj.get_status_display(),
         amount(sum(line.cost_minor or 0 for line in obj.lines.all())))
        for obj in receipts.select_related("supplier").prefetch_related("lines").order_by("business_date", "pk")
    ]
    return ("Receipt date", "Reference", "Supplier", "Status", "Original receipt value"), rows + [
        ("", "Total original value", "", "", sum((row[4] for row in rows), amount(0))),
    ]


def render_document(request, document, *, pdf_url, xlsx_url="", back=None):
    return render(request, "reports/document.html", {
        "section": "reports", "document": document, "pdf_url": pdf_url, "xlsx_url": xlsx_url, "back": back,
        "display_rows": [[display(value) for value in row] for row in document.rows],
    })


def reports_index(request):
    return render(request, "reports/index.html", {
        "section": "reports", "tabs": tabs(), "reports": [
            (name, reverse("report_file", args=[key, "print"])) for key, name in REPORTS.items()
        ],
    })


def report_file(request, key, kind):
    if key not in REPORTS or kind not in ("print", "pdf", "xlsx"):
        raise Http404
    form, period = get_period(request)
    if period is None and key != "inventory":
        return render(request, "reports/analysis.html", {
            "section": "reports", "title": REPORTS[key], "tabs": tabs(), "period_form": form,
        }, status=400)
    headers, rows = table(key, period)
    profile = BusinessProfile.objects.first()
    scope = "Current inventory balance" if key == "inventory" else f"{period.start} through {period.end}, inclusive"
    generated = timezone.localtime().strftime("%Y-%m-%d %H:%M %Z")
    document = Document(REPORTS[key], (profile.name if profile else "COSTRA", scope, f"Generated {generated} · IQD"),
                        headers, tuple(rows))
    if kind == "pdf":
        return pdf_file(document, key)
    if kind == "xlsx":
        return xlsx_file(document, key)
    query = request.GET.urlencode()
    suffix = f"?{query}" if query else ""
    return render(request, "reports/document.html", {
        "section": "reports", "document": document,
        "pdf_url": reverse("report_file", args=[key, "pdf"]) + suffix,
        "xlsx_url": reverse("report_file", args=[key, "xlsx"]) + suffix,
        "back": reverse("reports_index"), "period_form": form if key != "inventory" else None,
        "period": period if key != "inventory" else None,
        "display_rows": [[display(value) for value in row] for row in rows],
    })
