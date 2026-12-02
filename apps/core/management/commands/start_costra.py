import os
import socket
import threading
import webbrowser
from _thread import interrupt_main
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

from apps.core.backups import BackupError, create_backup, lock
from apps.core.backup_notices import notify_backup


class Command(BaseCommand):
    help = "Start the local COSTRA server with a startup backup and restore coordination."

    def add_arguments(self, parser):
        parser.add_argument("--port", type=int, default=8000)
        parser.add_argument("--open", action="store_true")

    def handle(self, port, open, **options):
        if not 1 <= port <= 65535:
            raise CommandError("Choose a valid local TCP port.")
        try:
            with lock("server"):
                with socket.socket() as probe:
                    try:
                        probe.bind(("127.0.0.1", port))
                    except OSError as exc:
                        raise CommandError(f"Local port {port} is already in use.") from exc
                archive, created = create_backup("auto")
                if created:
                    notify_backup(archive.name, "The daily backup was created at startup.")
                active = settings.LOCAL_DIR / "server.active"
                stop = settings.LOCAL_DIR / "server.stop"
                token = uuid4().hex
                stopped = threading.Event()
                active.write_text(token, encoding="ascii")
                stop.unlink(missing_ok=True)
                os.environ["COSTRA_MANAGED_SERVER"] = "1"
                origin = f"http://127.0.0.1:{port}"
                threading.Thread(target=watch_stop, args=(stop, token, stopped), daemon=True).start()
                if open:
                    threading.Thread(target=open_browser, args=(origin, stopped), daemon=True).start()
                try:
                    call_command("runserver", f"127.0.0.1:{port}", use_reloader=False)
                finally:
                    stopped.set()
                    active.unlink(missing_ok=True)
                    stop.unlink(missing_ok=True)
                    os.environ.pop("COSTRA_MANAGED_SERVER", None)
        except (BackupError, OSError) as exc:
            raise CommandError(str(exc)) from exc


def watch_stop(path, token, stopped):
    while not stopped.wait(0.2):
        try:
            matches = path.read_text(encoding="ascii") == token
        except OSError:
            continue
        if matches:
            interrupt_main()
            return


def open_browser(origin, stopped):
    for _ in range(25):
        if stopped.wait(0.2):
            return
        try:
            with urlopen(f"{origin}/login/", timeout=0.5):
                pass
        except (OSError, URLError):
            continue
        if not stopped.is_set():
            webbrowser.open(origin)
        return
