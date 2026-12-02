from django.db import models
from django.conf import settings


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class BusinessProfile(TimestampedModel):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True)
    contact = models.CharField(max_length=200, blank=True)
    invoice_details = models.TextField(blank=True)
    logo = models.ImageField(upload_to="business/", blank=True)
    default_variant_threshold = models.PositiveIntegerField(default=0)
    calculator_defaults = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="core_single_business_profile"),
        ]


class WorkspacePreference(TimestampedModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    onboarding_completed_at = models.DateTimeField(null=True, blank=True)


class Activity(TimestampedModel):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=80)
    entity = models.CharField(max_length=80)
    reference = models.CharField(max_length=120)
    summary = models.TextField(blank=True)


class LoginThrottle(models.Model):
    failures = models.PositiveSmallIntegerField(default=0)
    last_failure = models.DateTimeField(null=True)
    blocked_until = models.DateTimeField(null=True)


class Notice(TimestampedModel):
    key = models.CharField(max_length=160, unique=True)
    message = models.CharField(max_length=240)
    url = models.CharField(max_length=200)
    read_at = models.DateTimeField(null=True, blank=True)
