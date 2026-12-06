"""Draft tests; no real credential or provider calls."""
import hashlib
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from fastapi import HTTPException
from fastapi.testclient import TestClient

from aibotmanh.ai_connections import (Selection, assert_route_current, new_pkce, read_selection,
                                     resolve_settings, save_selection, status)
from aibotmanh.api import create_app
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY
from aibotmanh.providers import ConfigurationError, ModelSettings, VILAO_BASE_URL, VILAO_CHAT_KEY
from aibotmanh.storage import SCHEMA_VERSION, initialize, connect
from scripts.backup_database import backup


class AIConnectionsTests(unittest.TestCase):
    def test_model_catalog_uses_entered_or_saved_key_without_exposing_or_saving_draft_key(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        owner = "catalog-owner-fixture-credential"
        key = "catalog-provider-only-test-credential"
        self.enterContext(patch.dict(os.environ, {"APP_TOKEN": owner}, clear=True))
        client = self.enterContext(TestClient(create_app(path), base_url="https://testserver"))
        client.headers["Authorization"] = "Bearer " + owner
        route = "/api/ai-connections/models?project_id=1"
        payload = {"mode": "vilao_key", "api_key": key}
        with patch("aibotmanh.ai_connections.json_response", return_value={
            "data": [{"id": "fixture-chat"}, {"id": key}, {"id": "https://untrusted.invalid"}, {"id": "fixture-chat"}],
        }) as remote:
            self.assertEqual(client.post("http://testserver"+route, json=payload).status_code, 403)
            result = client.post(route, json=payload)
            self.assertEqual(result.json(), {"models": ["fixture-chat"], "partial": False})
            self.assertEqual(read_selection(path, 1)["mode"], "legacy")
            self.assertEqual(read_selection(path, 1)["saved_key_modes"], [])
            remote.assert_called_once_with(VILAO_BASE_URL+"/models", {"Authorization": "Bearer "+key}, limit=524288)
        with patch("aibotmanh.ai_connections.json_response", return_value={
            "models": [{"name": "models/gemini-fixture", "supportedGenerationMethods": ["generateContent"]},
                       {"name": "models/embedding-fixture", "supportedGenerationMethods": ["embedContent"]}],
            "nextPageToken": "fixture-page",
        }) as remote:
            result = client.post(route, json={"mode": "gemini_key", "api_key": key})
            self.assertEqual(result.json(), {"models": ["gemini-fixture"], "partial": True})
            remote.assert_called_once_with("https://generativelanguage.googleapis.com/v1beta/models?pageSize=100",
                                           {"x-goog-api-key": key}, limit=524288)

    def test_inference_test_is_owner_only_revision_fenced_and_budgeted_without_chat_context(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        owner = "probe-owner-fixture-credential-1234"
        key = "probe-provider-only-test-credential"
        self.enterContext(patch.dict(os.environ, {"APP_TOKEN": owner, VILAO_CHAT_KEY: key}, clear=True))
        client = self.enterContext(TestClient(create_app(path)))
        client.headers["Authorization"] = "Bearer " + owner
        selected = client.put("/api/ai-connections?project_id=1",
                              json={"mode": "vilao_key", "model": "fixture-chat"}).json()
        note = "PRIVATE TEST FIXTURE MEMORY"
        client.post("/api/memory", json={"project_id": 1, "content": note})
        reader = client.post("/api/projects/1/credentials", json={"label": "Fixture", "role": "editor"}).json()
        route = "/api/ai-connections/test?project_id=1"
        payload = {"revision": selected["revision"]}
        headers = {"Idempotency-Key": "probe-request-fixture-100"}
        fixture = MagicMock()
        fixture.open.return_value.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": "AI connection OK"}}],
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        }).encode()
        with patch("aibotmanh.providers.urllib.request.build_opener", return_value=fixture):
            self.assertEqual(client.post(route, json=payload, headers={
                **headers, "Authorization": "Bearer "+reader["token"]}).status_code, 403)
            self.assertEqual(client.post(route, json={"revision": 0}, headers=headers).status_code, 409)
            result = client.post(route, json=payload, headers=headers)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["status"], "inference_verified")
            self.assertEqual(client.post(route, json=payload, headers=headers).status_code, 409)
        fixture.open.assert_called_once()
        sent = json.loads(fixture.open.call_args.args[0].data)
        self.assertEqual(sent["model"], "fixture-chat")
        self.assertEqual(sent["max_tokens"], 128)
        self.assertNotIn(note, json.dumps(sent))
        self.assertEqual(client.get("/api/chat?project_id=1").json(), [])
        budget = client.get("/api/budget?project_id=1").json()
        self.assertEqual((budget["requests"], budget["output_tokens"]), (1, 4))
        usage = client.get("/api/usage?project_id=1").json()
        self.assertEqual([row["source"] for row in usage], ["model_test"])
        with patch("aibotmanh.providers.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = HTTPError(VILAO_BASE_URL, 402, "private fixture body", {}, None)
            reply = client.post(route, json=payload, headers={"Idempotency-Key": "probe-request-fixture-402"})
        self.assertEqual(reply.status_code, 502)
        self.assertIn("không đủ số dư", reply.json()["detail"])
        self.assertNotIn("private fixture body", reply.text)

    def test_dashboard_key_is_encrypted_scoped_and_fenced_by_selection_revision(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        key = "dashboard-vilao-fixture-credential"
        owner = "dashboard-workspace-fixture-owner"
        vault = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
        self.enterContext(patch.dict(os.environ, {"APP_TOKEN": owner, PROVIDER_VAULT_KEY: vault}, clear=True))
        client = self.enterContext(TestClient(create_app(path), base_url="https://testserver"))
        client.headers["Authorization"] = "Bearer " + owner
        route = "/api/ai-connections?project_id=1"
        payload = {"mode": "vilao_key", "model": "fixture-model", "api_key": key}
        self.assertEqual(client.put("http://testserver"+route, json=payload).status_code, 403)
        self.assertEqual(client.put(route, json={**payload, "api_key": owner}).status_code, 422)
        self.assertEqual(client.put(route, json={**payload, "mode": "legacy", "model": ""}).status_code, 422)
        other = client.post("/api/projects", json={"name": "Dashboard fixture second project"}).json()["id"]
        editor = client.post("/api/projects/1/credentials", json={"label": "Fixture", "role": "editor"}).json()
        scoped = {"Authorization":"Bearer "+editor["token"]}
        self.assertEqual(client.put(route, json=payload, headers=scoped).status_code, 403)
        reused = client.put(route, json={**payload, "api_key": editor["token"]})
        self.assertEqual(reused.status_code, 422)
        self.assertNotIn(editor["token"], reused.text)
        result = client.put(route, json=payload)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["saved_key_modes"], ["vilao_key"])
        self.assertNotIn(key, result.text)
        self.assertNotIn(key, client.get(route, headers=scoped).text)
        current = resolve_settings(path, 1)
        self.assertEqual((current.base_url, current.api_key), (VILAO_BASE_URL, key))
        restored = path.with_name("saved-key-backup.db")
        backup(path, restored)
        self.assertNotIn(key.encode(), restored.read_bytes())
        self.assertEqual(resolve_settings(restored, 1).api_key, key)
        fixture = MagicMock()
        fixture.open.return_value.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": "DASHBOARD CHAT FIXTURE"}}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 3},
        }).encode()
        with patch("aibotmanh.providers.urllib.request.build_opener", return_value=fixture):
            chat = client.post("/api/chat?project_id=1", json={"message": "Dashboard fixture chat"})
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertEqual(fixture.open.call_args.args[0].get_header("Authorization"), "Bearer " + key)
        self.assertNotIn(key, chat.text)
        with connect(path) as db:
            ciphertext = db.execute("SELECT sealed FROM ai_provider_keys WHERE project_id=1").fetchone()[0]
            self.assertNotIn(key.encode(), ciphertext)
            db.execute("INSERT INTO ai_provider_keys VALUES(?,'vilao_key',?)", (other, ciphertext))
        other_route = f"/api/ai-connections?project_id={other}"
        other_result = client.put(other_route, json={"mode": "vilao_key", "model": "fixture-model"})
        self.assertEqual(other_result.status_code, 503)
        self.assertEqual(client.get(other_route).json()["mode"], "legacy")
        with patch.dict(os.environ, {VILAO_CHAT_KEY: "environment-only-fixture", PROVIDER_VAULT_KEY: ""}):
            with self.assertRaises(ConfigurationError):
                resolve_settings(path, 1)
        self.assertEqual(client.put(route, json={"mode": "openai_key", "model": "fixture-model"}).status_code, 200)
        with self.assertRaises(ConfigurationError):
            resolve_settings(path, 1)
        self.assertEqual(client.put(route, json={"mode": "vilao_key", "model": "fixture-next"}).status_code, 200)
        with connect(path) as db, self.assertRaises(HTTPException) as stale:
            assert_route_current(db, 1, current)
        self.assertEqual(stale.exception.status_code, 409)
        self.assertEqual(resolve_settings(path, 1).api_key, key)
        self.assertEqual(client.delete(route).json()["saved_key_modes"], [])

    def test_schema_13_adds_provider_vault_storage_and_preserves_provider_on_restore(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.db"
        initialize(path)
        save_selection(path, 1, Selection(mode="vilao_key", model="fixture-model"))
        with connect(path) as db:
            db.execute("DROP TABLE ai_provider_keys")
            db.execute("PRAGMA user_version=13")
        initialize(path)
        initialize(path)
        restored = path.with_name("backup.db")
        backup(path, restored)
        with connect(restored) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(read_selection(restored, 1)["model"], "fixture-model")
        self.assertEqual(read_selection(restored, 1)["saved_key_modes"], [])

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
