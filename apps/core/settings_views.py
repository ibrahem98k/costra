from django import forms
from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalog.models import Product, Variant
from apps.core.images import StoredImage, clean_raster, raster_field, raster_response
from apps.core.listing import cell, listing
from apps.core.models import Activity, BusinessProfile, Notice, WorkspacePreference
from apps.inventory.models import LowStockAlert, Material
from apps.production.models import Batch
from apps.sales.models import Customer, Order


class BusinessForm(forms.ModelForm):
    logo = raster_field()
    default_fixed = forms.DecimalField(label="Default scenario fixed expenses (IQD)", required=False,
                                       min_value=0, max_digits=13, decimal_places=2)
    default_variable = forms.DecimalField(label="Default scenario variable selling cost (IQD)", required=False,
                                          min_value=0, max_digits=13, decimal_places=2)

    class Meta:
        model = BusinessProfile
        fields = ("name", "address", "contact", "invoice_details", "logo", "default_variant_threshold",
                  "default_fixed", "default_variable")
        widgets = {"address": forms.Textarea(attrs={"rows": 2}), "invoice_details": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.logo:
            self.initial["logo"] = StoredImage(self.instance.logo, reverse("business_logo"))
        self.initial.update(self.instance.calculator_defaults)

    def clean_logo(self):
        return clean_raster(self.cleaned_data["logo"], self.instance.logo)

    def save(self, commit=True):
        self.instance.calculator_defaults = {
            name: str(self.cleaned_data[name]) for name in ("default_fixed", "default_variable")
            if self.cleaned_data[name] is not None
        }
        return super().save(commit)


def settings_home(request):
    from apps.core.demo import DEMO_KEY

    profile = BusinessProfile.objects.first() or BusinessProfile()
    form = BusinessForm(request.POST if request.method == "POST" else None, request.FILES or None, instance=profile)
    if form.is_bound and form.is_valid():
        form.save()
        messages.success(request, "Business settings saved.")
        return redirect("settings_home")
    return render(request, "core/settings.html", {
        "section": "settings", "form": form,
        "demo": Activity.objects.filter(entity="demo", reference=DEMO_KEY).exists(),
    })


def business_logo(request):
    return raster_response(get_object_or_404(BusinessProfile, pk=1).logo)


def activity(request):
    items = Activity.objects.select_related("actor").order_by("-created_at", "-id")
    return listing(
        request, title="Activity log", section="settings", objects=items,
        headings=("Time", "Actor", "Action", "Entity", "Reference", "Summary"),
        row=lambda x: (
            cell(timezone.localtime(x.created_at).strftime("%Y-%m-%d %H:%M")),
            cell(x.actor.get_username() if x.actor else "System"), cell(x.action),
            cell(x.entity), cell(x.reference), cell(x.summary),
        ),
        actions=(("Settings", reverse("settings_home")),),
    )


def global_search(request):
    query = request.GET.get("q", "").strip()[:100]
    groups = []
    if query:
        configs = (
            ("Products", Product.objects.filter(Q(name__icontains=query) | Q(sku__icontains=query)), "product_detail",
             lambda x: (x.pk,)),
            ("Variants", Variant.objects.filter(Q(sku__icontains=query) | Q(product__name__icontains=query)).select_related("product"),
             "product_detail", lambda x: (x.product_id,)),
            ("Materials", Material.objects.filter(Q(name__icontains=query) | Q(sku__icontains=query)), "material_edit", lambda x: (x.pk,)),
            ("Orders", Order.objects.filter(Q(number__icontains=query) | Q(customer__name__icontains=query)), "order_detail", lambda x: (x.pk,)),
            ("Production batches", Batch.objects.filter(Q(code__icontains=query) | Q(variant__sku__icontains=query)), "batch_detail", lambda x: (x.pk,)),
            ("Customers", Customer.objects.filter(name__icontains=query), "customer_edit", lambda x: (x.pk,)),
        )
        for title, objects, view, arguments in configs:
            results = [(str(item), reverse(view, args=arguments(item))) for item in objects.order_by("pk")[:8]]
            if results:
                groups.append((title, results))
    return render(request, "core/search.html", {"query": query, "groups": groups})


def notifications(request):
    alerts = LowStockAlert.objects.filter(resolved_at__isnull=True).select_related("material", "variant__product").order_by("-created_at", "-pk")
    return render(request, "core/notifications.html", {
        "alerts": alerts[:100], "notices": Notice.objects.order_by("-created_at", "-pk")[:100],
    })


@require_POST
def mark_notifications(request):
    alerts = LowStockAlert.objects.filter(read_at__isnull=True, resolved_at__isnull=True)
    notices = Notice.objects.filter(read_at__isnull=True)
    chosen = request.POST.get("alert", "")
    now = timezone.now()
    if chosen == "all":
        alerts.update(read_at=now, updated_at=now)
        notices.update(read_at=now, updated_at=now)
    else:
        number = chosen.removeprefix("notice-")
        pk = number if number.isdecimal() and len(number) < 18 else 0
        source = notices if number != chosen else alerts
        get_object_or_404(source, pk=pk)
        source.filter(pk=pk).update(read_at=now, updated_at=now)
    return redirect("notifications")


TOUR = (
    ("Dashboard", "Choose a period to review revenue, costs, and profit. Inventory figures show current values.", "workspace"),
    ("Products", "Create a product and its size or color variants.", "products"),
    ("Inventory", "Add a supplier and record the first purchase before consuming raw materials.", "materials"),
    ("Production", "Create a recipe and complete a batch to establish its historical cost.", "batches"),
    ("Sales", "Choose the batches that fulfill each order line, then confirm and complete the order.", "orders"),
    ("Reports", "Review actual profit by effective date and download supporting financial reports.", "profit_analysis"),
)


def tour(request, step=1):
    if not 1 <= step <= len(TOUR):
        return redirect("onboarding")
    if request.method == "POST":
        WorkspacePreference.objects.update_or_create(
            user=request.user, defaults={"onboarding_completed_at": timezone.now()},
        )
        return redirect("workspace")
    title, guidance, route = TOUR[step - 1]
    return render(request, "core/tour.html", {
        "section": "settings", "title": title, "guidance": guidance, "url": reverse(route),
        "step": step, "total": len(TOUR), "previous": step - 1, "next": step + 1 if step < len(TOUR) else None,
    })
