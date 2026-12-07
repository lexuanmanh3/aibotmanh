"""Local API launch preflight and Keychain boundaries, without host changes."""

from contextlib import closing
import os
from pathlib import Path
import plistlib
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from aibotmanh.dev_control_state import ControlError
from aibotmanh.google_sheets import CREDENTIAL_FILE
from aibotmanh.local_test import local_provider_vault_key
from aibotmanh.mcp_local import SOURCE_ENV
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY, Vault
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

    @unittest.skipUnless(os.name == 'posix', 'POSIX launch account and file permissions')
    def test_reuses_launcher_vault_and_never_replaces_missing_or_unsafe_key(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
                patch.object(dev_runtime, 'api_owner_token', return_value='owner-fixture-' + 'x' * 36), \
                patch.object(dev_runtime, 'keychain_token', side_effect=ControlError('no optional token')):
            database = Path(folder) / 'workspace.db'
            key_path = database.with_suffix('.db.provider-vault.key')
            self.assertNotIn(PROVIDER_VAULT_KEY, dev_runtime.runtime_environment(database, 8000))
            self.assertFalse(key_path.exists())
            original = local_provider_vault_key(database)
            with patch.dict(os.environ, {PROVIDER_VAULT_KEY: original}):
                vault = Vault(provider_keys=True)
                aad = vault.aad('fixture', 1, 'vilao_key', 'selected')
                encrypted = vault.seal({'test': 'existing credential fixture'}, aad)
            with patch.dict(os.environ, dev_runtime.runtime_environment(database, 8000)):
                self.assertEqual(Vault(provider_keys=True).open(encrypted, aad)['test'], 'existing credential fixture')
            key_path.chmod(0o644)
            self.assertNotIn(PROVIDER_VAULT_KEY, dev_runtime.runtime_environment(database, 8000))
            self.assertEqual(key_path.read_text(), original)

    @unittest.skipUnless(os.name == 'posix', 'POSIX launch account and file permissions')
    def test_sheets_keychain_reference_resolves_only_to_owner_private_file(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
                patch.object(dev_runtime, 'api_owner_token', return_value='owner-fixture-' + 'x' * 36):
            database = Path(folder) / 'workspace.db'
            credential = Path(folder) / 'google-sheets.json'
            credential.write_text('{}', encoding='utf-8')
            credential.chmod(0o600)
            link = credential.with_name('link.json')
            link.symlink_to(credential)
            source = '1:' + 'a' * 32
            with patch.object(dev_runtime, 'keychain_token', side_effect=['', str(credential), source, '']) as keychain:
                environment = dev_runtime.runtime_environment(database, 8000)
                self.assertIn('com.aibotmanh.local-api.sheets-file.8000', [call.args[0] for call in keychain.call_args_list])
                self.assertEqual(environment[CREDENTIAL_FILE], str(credential.resolve()))
                self.assertEqual(environment[SOURCE_ENV], source)
            for rejected in (link, credential):
                if rejected == credential:
                    credential.chmod(0o644)
                with patch.object(dev_runtime, 'keychain_token', side_effect=['', str(rejected), '']):
                    self.assertNotIn(CREDENTIAL_FILE, dev_runtime.runtime_environment(database, 8000))

    def test_gateway_keychain_credential_is_separate_and_bound_to_default_loopback(self):
        owner = 'owner-fixture-' + 'x' * 36
        token = 'gateway-fixture-' + 'o' * 32
        database = Path('/tmp/workspace-fixture.db')
        with patch.dict(os.environ, {}, clear=True), patch.object(dev_runtime, 'api_owner_token', return_value=owner):
            for candidate, accepted in ((token, True), (owner, False)):
                with patch.object(dev_runtime, 'keychain_token', side_effect=['', '', candidate]) as keychain:
                    environment = dev_runtime.runtime_environment(database, 8000)
                self.assertEqual('OPENCLAW_GATEWAY_TOKEN' in environment, accepted)
                keychain.assert_called_with('com.aibotmanh.local-api.openclaw.8000')
            with patch.dict(os.environ, {'OPENCLAW_GATEWAY_URL': 'ws://127.0.0.1:9999'}), \
                    patch.object(dev_runtime, 'keychain_token', return_value=token):
                self.assertNotIn('OPENCLAW_GATEWAY_TOKEN', dev_runtime.runtime_environment(database, 8000))
