from getpass import getpass

from django.contrib.auth import authenticate
from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import BackupError, restore_backup


class Command(BaseCommand):
    help = "Restore a named local backup after stopping COSTRA."

    def add_arguments(self, parser):
        parser.add_argument("archive")
        parser.add_argument("--username", default="admin")

    def handle(self, archive, username, **options):
        user = authenticate(username=username, password=getpass("Current administrator password: "))
        if not user or not user.is_superuser:
            raise CommandError("Administrator authentication failed.")
        if input(f"Type RESTORE to replace the database and media with {archive}: ") != "RESTORE":
            raise CommandError("Restore cancelled.")
        try:
            previous = restore_backup(archive)
        except (BackupError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"Restored {archive}. Previous state saved as {previous.name}.")
