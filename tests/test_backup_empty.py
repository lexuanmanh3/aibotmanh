from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.backup_database import backup


class BackupSourceTests(unittest.TestCase):
    def test_rejects_uninitialized_database_and_removes_new_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "empty.db"
            destination = Path(directory) / "snapshot.db"
            source.touch()
            with self.assertRaisesRegex(ValueError, "Source database is empty or uninitialized"):
                backup(source, destination)
            self.assertEqual(source.stat().st_size, 0)
            self.assertFalse(destination.exists())

    def test_accepts_initialized_database_with_empty_table(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.db"
            destination = Path(directory) / "snapshot.db"
            with closing(sqlite3.connect(source)) as connection:
                connection.execute("CREATE TABLE fixture(id INTEGER PRIMARY KEY)")
                connection.commit()
            self.assertEqual(backup(source, destination), destination.resolve())
            with closing(sqlite3.connect(destination)) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM fixture").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

    def test_corrupt_source_does_not_leave_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "corrupt.db"
            destination = Path(directory) / "snapshot.db"
            source.write_bytes(b"not a SQLite database")
            with self.assertRaises(sqlite3.DatabaseError):
                backup(source, destination)
            self.assertFalse(destination.exists())
