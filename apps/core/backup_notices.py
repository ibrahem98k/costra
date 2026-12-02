from django.urls import reverse

from apps.core.models import Notice


def notify_backup(key, message):
    Notice.objects.get_or_create(key=key, defaults={"message": message, "url": reverse("backups")})
