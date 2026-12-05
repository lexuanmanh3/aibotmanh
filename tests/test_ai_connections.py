"""Draft tests; no real credential or provider calls."""
import hashlib
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from aibotmanh.ai_connections import new_pkce, read_selection, save_selection, resolve_settings, Selection, status
from aibotmanh.api import create_app
from aibotmanh.providers import ConfigurationError, ModelSettings, VILAO_BASE_URL, VILAO_CHAT_KEY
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

    def test_vilao_project_api_uses_fixed_endpoint_and_dedicated_key(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        key = "vilao-chat-only-fixture-credential"
        owner = "workspace-owner-vilao-test-fixture"
        env = {"APP_TOKEN": owner, "VILAO_API_KEY": "coding-only-fixture-credential",
               "LLM_BASE_URL": "https://ignored.example/v1", "LLM_API_KEY": "legacy-fixture"}
        self.enterContext(patch.dict(os.environ, env, clear=True))
        client = self.enterContext(TestClient(create_app(path)))
        client.headers["Authorization"] = "Bearer " + owner
        route = "/api/ai-connections?project_id=1"
        model = "claude-opus-5"
        selection = client.put(route, json={"mode": "vilao_key", "model": model})
        self.assertEqual(selection.json()["status"], "blocked")
        self.assertEqual(client.post("/api/chat?project_id=1", json={"message": "Fixture"}).status_code, 503)
        other = client.post("/api/projects", json={"name": "Other fixture"}).json()["id"]
        self.assertEqual(client.get(f"/api/ai-connections?project_id={other}").json()["mode"], "legacy")
        reader = client.post("/api/projects/1/credentials", json={"label": "Fixture", "role": "editor"}).json()
        editor = {"Authorization": "Bearer " + reader["token"]}
        self.assertEqual(client.put(route, headers=editor, json={"mode": "disabled"}).status_code, 403)

        with patch.dict(os.environ, {VILAO_CHAT_KEY: key}):
            public = client.get(route)
            self.assertEqual(public.json()["provider"], "vilao")
            self.assertNotIn(key, public.text)
            probe_route = "/api/ai-connections/check?project_id=1"
            with patch("aibotmanh.ai_connections.json_response",
                       side_effect=[{"data": [{"id": "different-model"}]}, {"data": [{"id": model}]}]) as request:
                self.assertEqual(client.post(probe_route).json()["status"], "error")
                self.assertEqual(client.post(probe_route).json()["status"], "metadata_verified")
                request.assert_called_with(VILAO_BASE_URL + "/models", {"Authorization": "Bearer " + key}, limit=262144)

            fixture = MagicMock()
            fixture.open.return_value.__enter__.return_value.read.return_value = json.dumps({
                "choices": [{"message": {"content": "VILAO CHAT FIXTURE"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            }).encode()
            with patch("aibotmanh.providers.urllib.request.build_opener", return_value=fixture):
                reply = client.post("/api/chat?project_id=1", json={"message": "Fixture"})
            self.assertEqual(reply.status_code, 200, reply.text)
            self.assertEqual(reply.json()["usage"]["completion_tokens"], 7)
            request = fixture.open.call_args.args[0]
            self.assertEqual(request.full_url, VILAO_BASE_URL + "/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + key)
            self.assertEqual(json.loads(request.data)["max_tokens"], 2000)
            self.assertEqual(client.get("/api/usage?project_id=1").json()[0]["provider"], "vilao")

    def test_vilao_key_cannot_follow_other_provider_or_coding_key(self):
        key = "vilao-chat-only-fixture-credential"
        custom = {"LLM_PROVIDER": "openai-compatible", "LLM_MODEL": "fixture-model",
                  "LLM_BASE_URL": "https://other.example/v1", "LLM_API_KEY": " " + key,
                  VILAO_CHAT_KEY: key}
        with self.assertRaises(ConfigurationError):
            ModelSettings.from_env(custom)
        for credential in ("VILAO_API_KEY", "AIBOTMANH_OPENAI_API_KEY", "AIBOTMANH_GEMINI_API_KEY"):
            with self.assertRaises(ConfigurationError):
                ModelSettings.from_env({"LLM_PROVIDER": "vilao", "LLM_MODEL": "fixture-model",
                                        VILAO_CHAT_KEY: key, credential: key})
