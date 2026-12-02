from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.models import Activity
from apps.finance.models import Expense, ExpenseReversal
from apps.reports.periods import business_today
from apps.reports.targets import maybe_notify_target


@transaction.atomic
def post_expense(expense_id, *, actor):
    expense = Expense.objects.select_related("category").get(pk=expense_id)
    if expense.posted_at:
        raise ValidationError("This expense was already posted.")
    if expense.business_date > business_today() or not expense.category.active:
        raise ValidationError("Use an active category and an effective date through today.")
    expense.posted_at = timezone.now()
    expense.save(update_fields=["posted_at", "updated_at"])
    Activity.objects.create(actor=actor, action="post", entity="expense", reference=expense.reference)
    return expense


@transaction.atomic
def reverse_expense(expense_id, *, actor, business_date, reason):
    expense = Expense.objects.get(pk=expense_id)
    if not expense.posted_at or ExpenseReversal.objects.filter(expense=expense).exists():
        raise ValidationError("Only a posted expense can be reversed once.")
    if not reason.strip() or not expense.business_date <= business_date <= business_today():
        raise ValidationError("Enter a reason and a date from posting through today.")
    reversal = ExpenseReversal.objects.create(expense=expense, business_date=business_date, reason=reason)
    Activity.objects.create(actor=actor, action="reverse", entity="expense", reference=expense.reference, summary=reason)
    maybe_notify_target(business_date)
    return reversal
