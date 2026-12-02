from datetime import date

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.core.demo import seed


class Command(BaseCommand):
    help = "Populate an empty COSTRA workspace with reproducible fictional demonstration data."

    def add_arguments(self, parser):
        parser.add_argument("--reference", type=date.fromisoformat)

    def handle(self, reference, **options):
        try:
            created = seed(reference)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        self.stdout.write("Fictional demonstration data created." if created else "Demo data already exists.")
