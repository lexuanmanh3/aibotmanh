from pathlib import Path
import tempfile
import unittest

from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from scripts.backup_database import backup


class BackupTests(unittest.TestCase):
    def test_backup_restore_preserves_records_and_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.db"
            snapshot = Path(directory) / "snapshot.db"
            restored = Path(directory) / "restored.db"
            initialize(source)
            with connect(source) as connection:
                connection.execute("INSERT INTO memory(project_id,content) VALUES(1,'BACKUP TEST FIXTURE')")
            backup(source, snapshot)
            backup(snapshot, restored)
            initialize(restored)
            with connect(restored) as connection:
                self.assertEqual(connection.execute("SELECT content FROM memory WHERE id=4").fetchone()[0], "BACKUP TEST FIXTURE")
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_no_overwrite_or_accidental_creation_of_missing_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.db"
            destination = Path(directory) / "existing.db"
            with self.assertRaises(FileNotFoundError):
                backup(source, destination)
            self.assertFalse(source.exists())
            initialize(source)
            destination.write_bytes(b"existing private backup fixture")
            with self.assertRaises(FileExistsError):
                backup(source, destination)
            self.assertEqual(destination.read_bytes(), b"existing private backup fixture")
            with self.assertRaises(ValueError):
                backup(source, source)
