"""Draft tests; no real credential or provider calls."""
import hashlib
import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aibotmanh.ai_connections import new_pkce, read_selection, save_selection, resolve_settings, Selection, status
from aibotmanh.providers import ConfigurationError
from aibotmanh.storage import initialize, connect


class AIConnectionsTests(unittest.TestCase):
    def test_pkce_s256(self):
        a, b = new_pkce(), new_pkce()
        self.assertNotEqual(a["state"], b["state"])
        expected = base64.urlsafe_b64encode(hashlib.sha256(a["verifier"].encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(a["challenge"], expected)

    def test_project_selection_and_no_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.db"
            initialize(path)
            initialize(path)
            with connect(path) as db:
                p = db.execute("SELECT id FROM projects WHERE name='VIMICRO'").fetchone()[0]
                other = db.execute("INSERT INTO projects(name,description) VALUES('Other','')").lastrowid
            save_selection(path, p, Selection(mode="gemini_key", model="gemini-test"))
            self.assertEqual(read_selection(path, other)["mode"], "legacy")
            with patch.dict(os.environ, {"AIBOTMANH_GEMINI_API_KEY":"", "OPENAI_API_KEY":"fixture-key", "OPENAI_MODEL":"fixture-model"}, clear=True):
                with self.assertRaises(ConfigurationError):
                    resolve_settings(path, p)
                self.assertFalse(status(path,p)["configured"])
            save_selection(path,p,Selection(mode="disabled"))
            with self.assertRaises(ConfigurationError):
                resolve_settings(path,p)
            save_selection(path,p,Selection(mode="chatgpt_oauth"))
            self.assertEqual(status(path,p)["status"],"blocked")
