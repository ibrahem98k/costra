import os
import signal
import subprocess
import sys
from pathlib import Path

from scripts.init_local import initialize_secret

SERVICE_ID = 10001
DATA_MOUNT = Path("/var/data")


def prepare_volume():
    mounts = Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines()
    if not any(line.split()[4] == str(DATA_MOUNT) for line in mounts):
        raise SystemExit("Mount a persistent volume at /var/data before starting COSTRA.")
    data = DATA_MOUNT / "costra"
    if data.is_symlink():
        raise SystemExit("The COSTRA data directory must be on the mounted volume.")
    data.mkdir(mode=0o700, exist_ok=True)
    if os.getuid() == 0:
        os.chown(data, SERVICE_ID, SERVICE_ID)
        os.setgroups([])
        os.setgid(SERVICE_ID)
        os.setuid(SERVICE_ID)
    return data


def initialize_workspace():
    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    from apps.catalog.models import Category, Product
    from apps.finance.models import Expense, ExpenseCategory
    from apps.inventory.models import Material, Purchase, Supplier
    from apps.production.models import Batch
    from apps.sales.models import Customer, Order

    call_command("migrate", interactive=False, verbosity=0)
    call_command("setup_admin", from_environment=True)
    os.environ.pop("COSTRA_ADMIN_PASSWORD", None)
    business_models = (Category, Product, Material, Purchase, Supplier, Batch, Customer, Order, Expense, ExpenseCategory)
    if os.environ.get("COSTRA_DEMO") == "1" and not any(model.objects.exists() for model in business_models):
        call_command("seed_costra")
    if not get_user_model().objects.filter(is_superuser=True, is_active=True).exists():
        raise SystemExit("COSTRA requires an active administrator.")


def serve(port):
    command = [
        sys.executable, "-m", "gunicorn", "config.wsgi:application",
        "--bind", f"0.0.0.0:{port}", "--workers", "1", "--threads", "4", "--timeout", "120",
    ]
    with subprocess.Popen(command) as process:
        def terminate(_signal, _frame):
            if process.poll() is None:
                process.terminate()

        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGINT, terminate)
        return process.wait()


def main():
    os.umask(0o077)
    data = prepare_volume()
    os.environ["COSTRA_DATA_DIR"] = str(data)
    os.environ["COSTRA_HOSTED"] = "1"
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    initialize_secret(data)

    import django
    django.setup()
    from django.db import connections
    from apps.core.backups import create_backup, lock
    from apps.core.backup_notices import notify_backup

    port = int(os.environ.get("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise SystemExit("PORT must be between 1 and 65535.")
    with lock("server"):
        initialize_workspace()
        archive, created = create_backup("auto")
        if created:
            notify_backup(archive.name, "The daily backup was created at startup.")
        connections.close_all()
        os.environ["COSTRA_MANAGED_SERVER"] = "1"
        return serve(port)


if __name__ == "__main__":
    sys.exit(main())
