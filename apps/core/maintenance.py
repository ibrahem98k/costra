import logging
import os

from apps.core.backups import BackupError, create_backup
from apps.core.backup_notices import notify_backup
from apps.reports.periods import business_today

logger = logging.getLogger(__name__)


class MaintenanceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.finished_day = None

    def __call__(self, request):
        response = self.get_response(request)
        if os.environ.get("COSTRA_MANAGED_SERVER") != "1" or not request.user.is_authenticated:
            return response
        today = business_today()
        if self.finished_day != today:
            try:
                path, created = create_backup("auto")
            except (BackupError, OSError):
                logger.exception("Automatic COSTRA backup could not complete.")
                notify_backup(f"backup-auto-error-{today}", "The daily backup could not complete.")
            else:
                self.finished_day = today
                if created:
                    notify_backup(path.name, "The daily backup was created.")
        return response
