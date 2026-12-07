import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.config import RuntimeSettings


class ConfigurationTests(unittest.TestCase):
    def test_invalid_runtime_limits_rejected(self):
        for name, value in [('AIBOTMANH_MAX_BODY_BYTES', 'zero'), ('AIBOTMANH_MAX_BODY_BYTES', '1'), ('AIBOTMANH_WORKER_LEASE_SECONDS', '0')]:
            with self.subTest(name=name), patch.dict(os.environ, {name: value}), self.assertRaises(ValueError):
                RuntimeSettings.from_env()

    def test_local_test_rejects_missing_or_invalid_instance_id(self):
        for instance_id in (None, '', ' ', 'a' * 31, 'a' * 33, 'A' * 32, 'g' * 32, 'a' * 32 + '\n'):
            environment = {'AIBOTMANH_RUN_MODE': 'local-test'}
            if instance_id is not None:
                environment['AIBOTMANH_INSTANCE_ID'] = instance_id
            with self.subTest(instance_id=instance_id), patch.dict(os.environ, environment, clear=True):
                with self.assertRaisesRegex(ValueError, '^Invalid runtime mode or instance identifier$'):
                    RuntimeSettings.from_env()

    def test_workspace_allows_missing_or_empty_instance_id(self):
        for environment in ({}, {'AIBOTMANH_RUN_MODE': 'workspace', 'AIBOTMANH_INSTANCE_ID': ''}):
            with self.subTest(environment=environment), patch.dict(os.environ, environment, clear=True):
                config = RuntimeSettings.from_env()
                self.assertEqual(config.run_mode, 'workspace')
                self.assertEqual(config.instance_id, '')

    def test_both_runtime_modes_preserve_valid_instance_id(self):
        instance_id = '0123456789abcdef' * 2
        for mode in ('workspace', 'local-test'):
            environment = {'AIBOTMANH_RUN_MODE': mode, 'AIBOTMANH_INSTANCE_ID': instance_id}
            with self.subTest(mode=mode), patch.dict(os.environ, environment, clear=True):
                self.assertEqual(RuntimeSettings.from_env().instance_id, instance_id)

    def test_startup_requires_valid_owner_secret_without_import_side_effect(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'APP_TOKEN': ''}):
            path = Path(directory) / 'should-not-exist.db'
            application = create_app(path)
            self.assertFalse(path.exists())
            with self.assertRaises(Exception):
                with TestClient(application):
                    pass
            self.assertFalse(path.exists())

    def test_body_limit_including_streams_and_database_readiness(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'APP_TOKEN': 'config-test-only-'+'x'*32, 'AIBOTMANH_MAX_BODY_BYTES': '1024'}):
            path = Path(directory) / 'config.db'
            with TestClient(create_app(path)) as client:
                headers = {'Authorization': 'Bearer '+os.environ['APP_TOKEN'], 'Content-Type': 'application/json'}
                self.assertEqual(client.get('/ready').status_code, 200)
                self.assertEqual(client.post('/api/projects', content=b'x'*1025, headers=headers).status_code, 413)
                self.assertEqual(client.post('/api/projects', content=iter([b'x'*700, b'y'*700]), headers=headers).status_code, 413)
                self.assertEqual(client.post('/api/projects', json={'name': 'bounded fixture'}, headers=headers).status_code, 200)
                path.unlink()
                self.assertEqual(client.get('/ready').status_code, 503)
