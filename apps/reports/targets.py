from django.urls import reverse

from apps.core.models import Notice
from apps.finance.models import ProfitTarget
from apps.reports.financials import period_totals
from apps.reports.forms import month_period


def maybe_notify_target(effective_date):
    period = month_period(effective_date)
    target = ProfitTarget.objects.filter(month=period.start).first()
    if target and period_totals(period).operating_profit >= target.amount_minor:
        Notice.objects.get_or_create(
            key=f"profit-target-{period.start:%Y-%m}",
            defaults={
                "message": f"The {period.start:%B %Y} profit target was reached.",
                "url": reverse("edit_target") + f"?month={period.start.isoformat()}",
            },
        )
