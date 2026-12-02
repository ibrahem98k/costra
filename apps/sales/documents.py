from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from apps.reports.documents import Document, amount, pdf_file
from apps.reports.exports import render_document
from apps.sales.models import CreditNote, Invoice


def _identity(snapshot):
    business = snapshot["business"]
    customer = snapshot["customer"]
    return (
        business["name"], *(business[key] for key in ("address", "contact", "invoice_details") if business.get(key)),
        f"Customer: {customer['name']}",
        *(customer[key] for key in ("address", "contact") if customer.get(key)),
    )


def invoice_document(request, pk, kind):
    if kind not in ("print", "pdf"):
        raise Http404
    invoice = get_object_or_404(Invoice, order_id=pk)
    snapshot = invoice.snapshot
    rows = [
        (line["sku"], line["name"], line["variant"], line["quantity"], amount(line["price_minor"]),
         amount(line["discount_minor"]), amount(line["quantity"] * line["price_minor"] - line["discount_minor"]))
        for line in snapshot["lines"]
    ] + [("", "Total", "", "", "", "", amount(invoice.total_minor))]
    document = Document(
        f"Invoice {invoice.number}",
        (*_identity(snapshot), f"Order {snapshot['order_number']} · {invoice.business_date.isoformat()} · IQD"),
        ("SKU", "Product", "Variant", "Quantity", "Unit price", "Discount", "Net value"), tuple(rows),
    )
    if kind == "pdf":
        return pdf_file(document, invoice.number)
    return render_document(request, document, pdf_url=reverse("invoice_document", args=[pk, "pdf"]),
                           back=reverse("order_detail", args=[pk]))


def credit_document(request, pk, kind):
    if kind not in ("print", "pdf"):
        raise Http404
    credit = get_object_or_404(CreditNote.objects.select_related("return_record"), return_record_id=pk)
    snapshot = credit.snapshot
    rows = [(line["sku"], line["name"], line["quantity"], amount(line["credit_minor"])) for line in snapshot["lines"]]
    rows.append(("", "Total credit", "", amount(credit.total_minor)))
    document = Document(
        f"Credit note {credit.number}",
        (*_identity(snapshot), f"Original invoice {snapshot['invoice_number']} · {credit.business_date.isoformat()} · IQD"),
        ("SKU", "Product", "Quantity", "Credit"), tuple(rows),
    )
    if kind == "pdf":
        return pdf_file(document, credit.number)
    return render_document(request, document, pdf_url=reverse("credit_document", args=[pk, "pdf"]),
                           back=reverse("order_detail", args=[credit.return_record.order_id]))
