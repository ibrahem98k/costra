from django.db import models
from django.db.models import Q

from apps.core.models import TimestampedModel


class ExpenseCategory(TimestampedModel):
    name = models.CharField(max_length=100, unique=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Expense(TimestampedModel):
    class Classification(models.TextChoices):
        FIXED = "fixed", "Fixed"
        VARIABLE = "variable", "Variable"

    reference = models.CharField(max_length=64, unique=True)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    classification = models.CharField(max_length=8, choices=Classification)
    amount_minor = models.PositiveBigIntegerField()
    business_date = models.DateField(db_index=True)
    description = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="finance_expense_amount_positive"),
            models.CheckConstraint(
                condition=Q(classification__in=["fixed", "variable"]), name="finance_expense_classification_valid"
            ),
        ]


class ExpenseReversal(TimestampedModel):
    expense = models.OneToOneField(Expense, on_delete=models.PROTECT, related_name="reversal")
    business_date = models.DateField(db_index=True)
    reason = models.TextField()


class ProfitTarget(TimestampedModel):
    month = models.DateField(unique=True)
    amount_minor = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(month__day=1), name="finance_target_first_of_month"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="finance_target_positive"),
        ]
