import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.test import SimpleTestCase

from apps.core.backups import BackupError, create_backup, lock, restore_backup


class BackupTests(SimpleTestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.local = Path(scratch.name)
        self.database = self.local / "costra.sqlite3"
        self.media = self.local / "media"
        self.media.mkdir()
        self.settings_context = self.settings(LOCAL_DIR=self.local, MEDIA_ROOT=self.media)
        self.settings_context.enable()
        self.addCleanup(self.settings_context.disable)
        self.database_patch = patch("apps.core.backups.database_path", return_value=self.database)
        self.database_patch.start()
        self.addCleanup(self.database_patch.stop)
        with closing(sqlite3.connect(self.database)) as connection:
            for table in ("django_migrations", "auth_user", "inventory_material", "sales_order"):
                connection.execute(f"CREATE TABLE {table} (sample TEXT)")
            connection.execute("INSERT INTO inventory_material VALUES ('snapshot')")
            connection.commit()

    def test_snapshot_restores_database_and_media_and_keeps_previous_state(self):
        picture = self.media / "label.png"
        picture.write_bytes(b"original-media")
        (self.local / "secret.key").write_text("local secret")
        actual, created = create_backup()
        self.assertTrue(created)
        with ZipFile(actual) as archive:
            self.assertEqual(set(archive.namelist()), {"manifest.json", "costra.sqlite3", "media/label.png"})
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("UPDATE inventory_material SET sample = 'changed'")
            connection.commit()
        picture.write_bytes(b"changed-media")
        with lock("server"):
            with self.assertRaisesMessage(BackupError, "server is already running"):
                restore_backup(actual.name)
        previous = restore_backup(actual.name)
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT sample FROM inventory_material").fetchone(), ("snapshot",))
        self.assertEqual(picture.read_bytes(), b"original-media")
        self.assertTrue(previous.name.startswith("before-restore-"))
        with ZipFile(previous) as archive:
            self.assertEqual(archive.read("media/label.png"), b"changed-media")

    def test_rejects_unsafe_archive_and_preserves_original(self):
        actual, _ = create_backup()
        with ZipFile(actual, "a") as archive:
            archive.writestr("media/../../outside.txt", "unexpected")
        with self.assertRaisesMessage(BackupError, "unsafe"):
            restore_backup(actual.name)
        self.assertTrue(self.database.exists())
        self.assertFalse((self.local / "outside.txt").exists())

    def test_deduplicates_days_and_keeps_seven_automatic_and_manual_backups(self):
        manual, _ = create_backup()
        for index in range(9):
            day = date(2025, 1, 1) + timedelta(days=index)
            with patch("apps.core.backups.business_today", return_value=day):
                automatic, created = create_backup("auto")
                self.assertTrue(created)
                self.assertEqual(create_backup("auto"), (automatic, False))
        self.assertTrue(manual.exists())
        self.assertEqual(len(list(manual.parent.glob("auto-*.zip"))), 7)
