from django.core.paginator import Paginator
from django.shortcuts import render


def listing(request, *, title, section, objects, headings, row, actions=(), tabs=(), filters=(),
            period_form=None, period=None, totals=()):
    page = Paginator(objects, 25).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "core/listing.html", {
        "title": title, "section": section, "headings": headings,
        "rows": [list(zip(headings, row(obj), strict=True)) for obj in page],
        "page": page, "query": query.urlencode(),
        "actions": actions, "tabs": tabs, "filters": filters,
        "period_form": period_form, "period": period, "totals": totals,
    })


def cell(value, url="", *, numeric=False, image=""):
    return {"value": value, "url": url, "numeric": numeric, "image": image}


def iqd(minor):
    if minor is None:
        return "—"
    whole, fraction = divmod(abs(minor), 100)
    amount = f"{whole:,}" if not fraction else f"{whole:,}.{fraction:02}"
    return f"{'-' if minor < 0 else ''}{amount} IQD"
