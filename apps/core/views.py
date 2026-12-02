from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.db import transaction
from django.db.models import F
from django.shortcuts import render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect

from apps.core.models import LoginThrottle, WorkspacePreference
from apps.catalog.models import Product, Variant
from apps.inventory.models import LowStockAlert
from apps.production.models import Batch
from apps.reports.views import dashboard_financials


@login_not_required
def public_error(request, exception=None, status=500):
    titles = {403: "Access denied", 404: "Page unavailable", 500: "COSTRA could not load this page"}
    return render(request, "core/error.html", {"title": titles[status]}, status=status)


def csrf_failure(request, reason=""):
    return public_error(request, status=403)


@method_decorator(login_not_required, name="dispatch")
class WorkspaceLogin(LoginView):
    template_name = "core/login.html"
    redirect_authenticated_user = True
    max_attempts = 5
    cooldown = timedelta(minutes=5)

    @method_decorator(csrf_protect)
    @transaction.atomic
    def post(self, request, *args, **kwargs):
        throttle, _ = LoginThrottle.objects.get_or_create(pk=1)
        now = timezone.now()
        if throttle.blocked_until and throttle.blocked_until > now:
            form = self.get_form_class()()
            context = self.get_context_data(form=form, throttled=True)
            response = self.render_to_response(context, status=429)
            response.headers["Retry-After"] = str(int((throttle.blocked_until - now).total_seconds()) + 1)
            return response
        if throttle.blocked_until or (
            throttle.last_failure and now - throttle.last_failure >= self.cooldown
        ):
            throttle.failures = 0
            throttle.blocked_until = None

        form = self.get_form()
        if form.is_valid():
            throttle.delete()
            return self.form_valid(form)

        throttle.failures += 1
        throttle.last_failure = now
        if throttle.failures >= self.max_attempts:
            throttle.blocked_until = now + self.cooldown
        throttle.save()
        return self.form_invalid(form)


class WorkspacePasswordChange(PasswordChangeView):
    template_name = "core/password.html"
    success_url = reverse_lazy("workspace")

    def form_valid(self, form):
        response = super().form_valid(form)
        LoginThrottle.objects.all().delete()
        messages.success(self.request, "Password changed.")
        return response


def workspace(request):
    completed = Batch.objects.filter(status=Batch.Status.COMPLETED)
    batches = (
        completed.select_related("variant")
        .annotate(available_units=F("on_hand") - F("reserved"))
        .order_by("-business_date", "-id")[:8]
    )
    return render(request, "core/workspace.html", {
        **dashboard_financials(request),
        "product_count": Product.objects.filter(active=True).count(),
        "variant_count": Variant.objects.filter(active=True, product__active=True).count(),
        "batch_count": completed.count(),
        "batches": batches,
        "low_stock_count": LowStockAlert.objects.filter(resolved_at__isnull=True).count(),
        "show_tour": not WorkspacePreference.objects.filter(
            user=request.user, onboarding_completed_at__isnull=False,
        ).exists(),
    })
