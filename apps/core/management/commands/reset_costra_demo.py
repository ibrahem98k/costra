from datetime import date

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import BackupError, create_backup, lock
from apps.core.demo import DEMO_KEY, seed
from apps.core.models import Activity
from apps.reports.periods import business_today


class Command(BaseCommand):
    help = "Back up and replace operational data in a COSTRA demonstration workspace."

    def add_arguments(self, parser):
        parser.add_argument("--reference", type=date.fromisoformat)

    def handle(self, reference, **options):
        if reference and not date(1901, 1, 1) <= reference <= business_today():
            raise CommandError("Use a demonstration reference date from 1901 through today.")
        if not Activity.objects.filter(entity="demo", reference=DEMO_KEY).exists():
            raise CommandError("This workspace is not marked as a COSTRA demonstration.")
        if input("Type RESET DEMO to replace all demo workspace operational records: ") != "RESET DEMO":
            raise CommandError("Demo reset cancelled.")
        try:
            with lock("server"):
                archive, _ = create_backup()
                seed(reference, resetting=True)
        except (BackupError, OSError, ValidationError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Demo reset complete. Previous state saved as {archive.name}.")
