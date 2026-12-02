from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.backups import BackupError, lock


class Command(BaseCommand):
    help = "Ask this workspace's managed server to stop."

    def handle(self, **options):
        active = settings.LOCAL_DIR / "server.active"
        try:
            with lock("server"):
                self.stdout.write("COSTRA is already stopped.")
                return
        except BackupError:
            pass
        try:
            token = active.read_text(encoding="ascii")
        except FileNotFoundError as exc:
            raise CommandError("COSTRA is starting or stopping. Retry shortly.") from exc
        (settings.LOCAL_DIR / "server.stop").write_text(token, encoding="ascii")
        self.stdout.write("Stop requested for this workspace.")
