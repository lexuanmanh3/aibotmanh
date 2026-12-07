"""Local API launch preflight and Keychain boundaries, without host changes."""

from contextlib import closing
from pathlib import Path
import plistlib
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from aibotmanh.dev_control_state import ControlError
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from scripts.backup_database import backup
from scripts import dev_runtime


class DevelopmentRuntimeTests(unittest.TestCase):
    def test_serve_targets_existing_current_schema_database(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / 'workspace.db'
            with self.assertRaises(ControlError):
                dev_runtime.existing_database(database)
            self.assertFalse(database.exists())
            with closing(sqlite3.connect(database)) as db:
                db.execute(f'PRAGMA user_version={SCHEMA_VERSION - 1}')
            with self.assertRaises(ControlError):
                dev_runtime.existing_database(database)
            with closing(sqlite3.connect(database)) as db:
                db.execute(f'PRAGMA user_version={SCHEMA_VERSION}')
            with self.assertRaises(ControlError):
                dev_runtime.existing_database(database)
            workspace = Path(folder) / 'aibotmanh.db'
            initialize(workspace)
            self.assertEqual(dev_runtime.existing_database(workspace), workspace.resolve())

    def test_additive_tool_schema_upgrade_preserves_existing_sqlite_and_backup(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'before.db'
            saved = Path(folder) / 'saved.db'
            initialize(source)
            with connect(source) as db:
                db.execute('DROP TABLE tool_checks')
                db.execute('PRAGMA user_version=15')
                db.execute('INSERT INTO memory(project_id,content) VALUES(1,?)', ('RESTORE FIXTURE',))
            backup(source, saved)
            with self.assertRaises(ControlError):
                dev_runtime.existing_database(saved)
            self.assertEqual(dev_runtime.existing_database(saved, allow_v15_upgrade=True), saved.resolve())
            initialize(saved)
            initialize(saved)
            with connect(saved, read_only=True) as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM tool_checks').fetchone()[0], 0)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM memory WHERE content=?', ('RESTORE FIXTURE',)).fetchone()[0], 1)
            with connect(source, read_only=True) as db:
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 15)

    def test_auditor_startup_does_not_require_github_pat_or_embed_owner_in_plist(self):
        owner = 'owner-fixture-' + 'x' * 36
        database = Path('/tmp/workspace-fixture.db')
        with patch.object(dev_runtime, 'api_owner_token', return_value=owner), \
                patch.object(dev_runtime, 'keychain_token', side_effect=ControlError('fixture: no coding token')):
            environment = dev_runtime.runtime_environment(database, 8000)
        self.assertEqual(environment['APP_TOKEN'], owner)
        self.assertNotIn('CODING_GITHUB_TOKEN', environment)
        plist = plistlib.dumps(dev_runtime.launch_config(database, 8000))
        self.assertNotIn(owner.encode(), plist)
        self.assertNotIn(b'EnvironmentVariables', plist)
        self.assertIn(str(database).encode(), plist)

    def test_invalid_optional_coding_key_cannot_block_auditor_authentication(self):
        owner = 'owner-fixture-' + 'x' * 36
        with patch.object(dev_runtime, 'api_owner_token', return_value=owner), \
                patch.object(dev_runtime, 'keychain_token', return_value=owner):
            environment = dev_runtime.runtime_environment(Path('/tmp/workspace-fixture.db'), 8000)
        self.assertEqual(environment['APP_TOKEN'], owner)
        self.assertNotIn('CODING_GITHUB_TOKEN', environment)
