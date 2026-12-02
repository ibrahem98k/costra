from dataclasses import dataclass
from datetime import date, timedelta

from django.utils import timezone


@dataclass(frozen=True)
class Period:
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("The end date must be on or after the start date.")

    def previous(self):
        duration = self.end - self.start + timedelta(days=1)
        return Period(self.start - duration, self.start - timedelta(days=1))


def business_today() -> date:
    return timezone.localdate(timezone=timezone.get_default_timezone())
