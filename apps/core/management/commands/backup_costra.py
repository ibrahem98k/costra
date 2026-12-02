from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import BackupError, create_backup
from apps.core.backup_notices import notify_backup


class Command(BaseCommand):
    help = "Create a local COSTRA database and media backup."

    def handle(self, **options):
        try:
            path, _ = create_backup()
        except (BackupError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        notify_backup(path.name, "A manual backup was created.")
        self.stdout.write(path.name)
