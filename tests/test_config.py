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
