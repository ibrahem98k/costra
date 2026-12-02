import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from django.conf import settings
from django.utils import timezone

from apps.reports.periods import business_today

MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MEMBERS = 10_000


class BackupError(Exception):
    pass


def directory():
    place = settings.LOCAL_DIR / "backups"
    place.mkdir(parents=True, exist_ok=True)
    return place


@contextmanager
def lock(name):
    settings.LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    with (settings.LOCAL_DIR / f"{name}.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise BackupError(f"COSTRA {name} is already running.") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def database_path():
    return Path(settings.DATABASES["default"]["NAME"]).resolve()


def archive_path(name):
    if not name.startswith(("manual-", "auto-", "before-restore-")) or not name.endswith(".zip"):
        raise BackupError("Choose a COSTRA backup from the local backup directory.")
    if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-." for character in name):
        raise BackupError("Invalid backup name.")
    path = directory() / name
    if not path.is_file() or path.is_symlink():
        raise BackupError("Backup not found.")
    return path


def _snapshot(source, destination):
    if not source.is_file():
        raise BackupError("Create the local database before backing it up.")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as live:
        with closing(sqlite3.connect(destination)) as archived:
            live.backup(archived)


def create_backup(kind="manual"):
    if kind not in ("manual", "auto", "before-restore"):
        raise BackupError("Invalid backup type.")
    with lock("backup"):
        destination = directory()
        day = business_today().isoformat()
        existing = sorted(destination.glob(f"auto-{day}-*.zip"), reverse=True)
        if kind == "auto" and existing:
            return existing[0], False
        name = f"{kind}-{day}-{timezone.localtime():%H%M%S}-{uuid4().hex[:8]}.zip"
        final = destination / name
        media = Path(settings.MEDIA_ROOT)
        if media.is_symlink():
            raise BackupError("The media directory must be local to this workspace.")
        with tempfile.TemporaryDirectory(dir=destination, prefix="creating-") as scratch:
            stage = Path(scratch)
            database = stage / "costra.sqlite3"
            _snapshot(database_path(), database)
            archive = stage / "archive.zip"
            with ZipFile(archive, "w", compression=ZIP_DEFLATED) as bundle:
                bundle.writestr("manifest.json", json.dumps({"format": 1, "app": "COSTRA", "date": day, "type": kind}))
                bundle.write(database, "costra.sqlite3")
                for item in media.rglob("*"):
                    if item.is_file() and not item.is_symlink():
                        relative = item.relative_to(media)
                        if all(not (media / prefix).is_symlink() for prefix in relative.parents):
                            bundle.write(item, "media/" + relative.as_posix())
            with ZipFile(archive) as bundle:
                _validate_archive(bundle)
            archive.replace(final)
        if kind == "auto":
            for old in sorted(destination.glob("auto-*.zip"), reverse=True)[7:]:
                old.unlink()
        return final, True


def _validate_archive(bundle):
    entries = bundle.infolist()
    if len(entries) > MAX_MEMBERS or sum(entry.file_size for entry in entries) > MAX_ARCHIVE_BYTES:
        raise BackupError("The backup is too large to restore safely.")
    seen = set()
    for entry in entries:
        name = entry.filename
        path = PurePosixPath(name)
        normalized = name.casefold()
        valid = name in ("manifest.json", "costra.sqlite3") or (
            len(path.parts) > 1 and path.parts[0] == "media" and all(
                part not in (".", "..") and all(char.isascii() and (char.isalnum() or char in "-_.") for char in part)
                for part in path.parts[1:]
            )
        )
        if (not valid or path.as_posix() != name or entry.is_dir() or normalized in seen
                or any(part.endswith(".") or PureWindowsPath(part).is_reserved() for part in path.parts)):
            raise BackupError("The backup contains an unsafe or duplicate path.")
        seen.add(normalized)
    if not {"manifest.json", "costra.sqlite3"} <= seen:
        raise BackupError("The backup is missing its database or manifest.")
    try:
        if bundle.getinfo("manifest.json").file_size > 4096:
            raise BackupError("The backup manifest is too large.")
        manifest = json.loads(bundle.read("manifest.json"))
    except (ValueError, KeyError, BadZipFile) as exc:
        raise BackupError("The backup manifest is invalid.") from exc
    if not isinstance(manifest, dict) or manifest.get("app") != "COSTRA" or manifest.get("format") != 1:
        raise BackupError("This backup format is unsupported.")
    return entries


def _verify_database(path):
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as database:
            if database.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise BackupError("The archived database failed its integrity check.")
            tables = {name for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not {"django_migrations", "auth_user", "inventory_material", "sales_order"} <= tables:
                raise BackupError("The archive does not contain a COSTRA database.")
    except sqlite3.DatabaseError as exc:
        raise BackupError("The archived database is invalid.") from exc


def restore_backup(name):
    from django.db import connections

    path = archive_path(name)
    with lock("server"):
        database = database_path()
        media = Path(settings.MEDIA_ROOT)
        with tempfile.TemporaryDirectory(dir=settings.LOCAL_DIR, prefix="restoring-") as scratch:
            stage = Path(scratch)
            staged_media = stage / "media"
            staged_media.mkdir()
            try:
                with ZipFile(path) as bundle:
                    for entry in _validate_archive(bundle):
                        if entry.filename == "manifest.json":
                            continue
                        target = stage / entry.filename
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with bundle.open(entry) as source, target.open("xb") as output:
                            shutil.copyfileobj(source, output)
            except (BadZipFile, OSError, RuntimeError) as exc:
                raise BackupError("The backup could not be unpacked safely.") from exc
            staged_db = stage / "costra.sqlite3"
            _verify_database(staged_db)
            saved, _ = create_backup("before-restore")
            connections.close_all()
            if any(database.with_name(database.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
                raise BackupError("Close the processes using the SQLite database before restoring.")
            old_media = stage / "old-media"
            if media.exists():
                media.replace(old_media)
            try:
                staged_media.replace(media)
                staged_db.replace(database)
            except OSError as exc:
                if media.exists():
                    media.replace(staged_media)
                if old_media.exists():
                    old_media.replace(media)
                raise BackupError("The files are in use or could not be restored. The original database was retained.") from exc
            return saved
