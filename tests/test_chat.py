import concurrent.futures
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.providers import ProviderError
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from aibotmanh.system_checks import inspect_project


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "chat.db"
        self.token = "chat-owner-test-only-" + "c" * 32
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_", "APP_TOKEN"))}
        env.update(
            APP_TOKEN=self.token,
            LLM_PROVIDER="openai-compatible",
            LLM_BASE_URL="http://127.0.0.1:9999/v1",
            LLM_MODEL="chat-fixture-model",
            LLM_MAX_TOKENS="1000",
        )
        self.env = patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers["Authorization"] = "Bearer " + self.token
        self.project = self.client.get("/api/projects").json()[0]["id"]

    def test_provider_usage_metadata_never_leaks_secrets_or_invalid_numbers(self):
        key=self.client.post(f'/api/projects/{self.project}/credentials',json={'label':'TEST','role':'editor'}).json()['token']
        with patch('aibotmanh.chat.create_provider') as factory:
            factory.return_value.generate.return_value='USAGE TEST FIXTURE ONLY'
            factory.return_value.last_usage={'prompt_tokens':1,'completion_tokens':2,'total_tokens':3,'provider_debug':self.token}
            response=self.client.post(f'/api/chat?project_id={self.project}',json={'message':'test usage'},headers={'Authorization':'Bearer '+key})
        self.assertEqual(response.status_code,200)
        self.assertNotIn(self.token,response.text)
        self.assertEqual(response.json()['usage'],{'prompt_tokens':1,'completion_tokens':2,'total_tokens':3})
        from aibotmanh.providers import normalized_usage
        self.assertEqual(normalized_usage({'prompt_tokens':True,'completion_tokens':2**80,'total_tokens':float('inf'),'extra':'private'}),{})

    def test_chat_persists_history_uses_project_context_and_isolates_projects(self):
        other = self.client.post("/api/projects", json={"name": "OTHER CHAT FIXTURE"}).json()["id"]
        self.client.post("/api/memory", json={"project_id": self.project, "content": "VIMICRO PRIVATE CONTEXT FIXTURE"})
        self.client.post("/api/memory", json={"project_id": other, "content": "OTHER SECRET PROJECT MEMORY"})
        captured = []

        def fake_generate(messages):
            captured.append(messages)
            return "CHAT TEST FIXTURE ONLY: reply " + str(len(captured))

        with patch("aibotmanh.chat.create_provider") as factory:
            factory.return_value.generate.side_effect = fake_generate
            factory.return_value.last_usage = {"prompt_tokens": 20, "completion_tokens": 15}
            first = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "Xin chào VIMICRO"})
            self.assertEqual(first.status_code, 200, first.text)
            second = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "Hỏi tiếp về context"})
            self.assertEqual(second.status_code, 200, second.text)

        self.assertEqual(len(captured), 2)
        for prompt in captured:
            self.assertEqual(prompt[0]["role"], "system")
            self.assertNotIn("VIMICRO PRIVATE CONTEXT FIXTURE", prompt[0]["content"])
            self.assertNotIn("OTHER SECRET PROJECT MEMORY", prompt[1]["content"])
        second_payload = json.loads(captured[1][1]["content"])
        self.assertEqual(second_payload["recent_chat_chronological"][0]["content"], "Xin chào VIMICRO")
        self.assertEqual(second_payload["recent_chat_chronological"][1]["content"], "CHAT TEST FIXTURE ONLY: reply 1")
        self.assertEqual(self.client.get(f"/api/chat?project_id={other}").json(), [])

        with TestClient(create_app(self.path)) as restarted:
            restarted.headers["Authorization"] = "Bearer " + self.token
            history = restarted.get(f"/api/chat?project_id={self.project}").json()
        self.assertEqual(len(history), 4)
        self.assertEqual(history[0]["role"], "assistant")
        self.assertEqual(history[0]["content"], "CHAT TEST FIXTURE ONLY: reply 2")

    def test_chat_enforces_roles_auth_pause_tool_policy_and_clear_preserves_budget(self):
        other = self.client.post("/api/projects", json={"name": "SCOPE CHAT FIXTURE"}).json()["id"]
        reader = self.client.post(f"/api/projects/{self.project}/credentials", json={"label": "r", "role": "reader"}).json()["token"]
        editor = self.client.post(f"/api/projects/{self.project}/credentials", json={"label": "e", "role": "editor"}).json()["token"]

        with TestClient(create_app(self.path)) as anon:
            self.assertEqual(anon.get(f"/api/chat?project_id={self.project}").status_code, 401)
            self.assertEqual(anon.post(f"/api/chat?project_id={self.project}", json={"message": "hi"}).status_code, 401)
            self.assertEqual(anon.delete(f"/api/chat?project_id={self.project}").status_code, 401)

        self.assertEqual(self.client.get(f"/api/chat?project_id={self.project}", headers={"Authorization": "Bearer " + reader}).status_code, 200)
        self.assertEqual(self.client.post(f"/api/chat?project_id={self.project}", json={"message": "hi"}, headers={"Authorization": "Bearer " + reader}).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/chat?project_id={self.project}", headers={"Authorization": "Bearer " + reader}).status_code, 403)
        self.assertEqual(self.client.get(f"/api/chat?project_id={other}", headers={"Authorization": "Bearer " + editor}).status_code, 404)
        self.assertEqual(self.client.post(f"/api/chat?project_id={other}", json={"message": "hi"}, headers={"Authorization": "Bearer " + editor}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/chat?project_id={other}", headers={"Authorization": "Bearer " + editor}).status_code, 404)

        with patch("aibotmanh.chat.create_provider") as factory:
            factory.return_value.generate.return_value = "EDITOR CHAT FIXTURE ONLY"
            factory.return_value.last_usage = {"prompt_tokens": 10, "completion_tokens": 12}
            ok = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "hello"}, headers={"Authorization": "Bearer " + editor})
            self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(self.client.get(f"/api/usage?project_id={other}").json(), [])
        self.assertEqual(self.client.delete(f"/api/chat?project_id={self.project}", headers={"Authorization": "Bearer " + editor}).status_code, 403)

        self.client.put(f"/api/projects/{self.project}/pause", json={"paused": True})
        with patch.dict(os.environ, {"LLM_MODEL": ""}):
            self.assertEqual(self.client.post(f"/api/chat?project_id={self.project}", json={"message": "paused"}).status_code, 409)
            self.assertEqual(self.client.post("/api/chat?project_id=99999", json={"message": "missing"}).status_code, 404)
        self.client.put(f"/api/projects/{self.project}/pause", json={"paused": False})

        self.client.put(f"/api/projects/{self.project}/permissions", json={"tool": "draft.generate", "enabled": False})
        self.assertEqual(self.client.post(f"/api/chat?project_id={self.project}", json={"message": "denied"}).status_code, 403)

        before_budget = self.client.get(f"/api/budget?project_id={self.project}").json()
        self.assertEqual(before_budget["requests"], 1)
        self.assertEqual(before_budget["output_tokens"], 12)
        cleared = self.client.delete(f"/api/chat?project_id={self.project}")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json()["deleted"], 2)
        self.assertEqual(self.client.get(f"/api/chat?project_id={self.project}").json(), [])
        after_budget = self.client.get(f"/api/budget?project_id={self.project}").json()
        self.assertEqual(after_budget["requests"], 1)
        self.assertEqual(after_budget["output_tokens"], 12)

    def test_chat_budget_atomic_enforcement_and_provider_error_retains_unknown_bound(self):
        self.client.put(f"/api/projects/{self.project}/budget", json={"request_limit": 1, "output_token_limit": 1000})
        entered, release = threading.Event(), threading.Event()

        def slow_generate(messages):
            entered.set()
            release.wait(5)
            return "CONCURRENT CHAT FIXTURE"

        with patch("aibotmanh.chat.create_provider") as factory, concurrent.futures.ThreadPoolExecutor(2) as pool:
            factory.return_value.generate.side_effect = slow_generate
            factory.return_value.last_usage = None
            first = pool.submit(self.client.post, f"/api/chat?project_id={self.project}", json={"message": "one"})
            try:
                self.assertTrue(entered.wait(3))
                second = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "two"})
                self.assertEqual(second.status_code, 402)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5).status_code, 200)
            self.assertEqual(factory.return_value.generate.call_count, 1)

        budget = self.client.get(f"/api/budget?project_id={self.project}").json()
        self.assertEqual(budget["requests"], 1)
        self.assertEqual(budget["unknown_runs"], 1)
        self.assertEqual(budget["output_tokens"], 1000)
        usage_rows = self.client.get(f"/api/usage?project_id={self.project}").json()
        self.assertEqual(usage_rows[0]["source"], "chat")
        self.assertIsNone(usage_rows[0]["task_id"])

        self.client.put(f"/api/projects/{self.project}/budget", json={"request_limit": 5, "output_token_limit": 5000})
        with patch("aibotmanh.chat.create_provider") as factory:
            factory.return_value.generate.side_effect = ProviderError("outage")
            factory.return_value.last_usage = None
            failed = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "outage test"})
            self.assertEqual(failed.status_code, 502)
        self.assertEqual(self.client.get(f"/api/budget?project_id={self.project}").json()["unknown_runs"], 2)

        with patch.dict(os.environ, {"LLM_MODEL": ""}):
            missing = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "no model"})
            self.assertEqual(missing.status_code, 503)

        entered_clear, release_clear = threading.Event(), threading.Event()
        with patch("aibotmanh.chat.create_provider") as factory, concurrent.futures.ThreadPoolExecutor(2) as pool:
            def slow_reply(messages):
                entered_clear.set()
                release_clear.wait(5)
                return "LATE REPLY AFTER CLEAR"
            factory.return_value.generate.side_effect = slow_reply
            factory.return_value.last_usage = {"prompt_tokens": 4, "completion_tokens": 6}
            call = pool.submit(self.client.post, f"/api/chat?project_id={self.project}", json={"message": "race clear"})
            try:
                self.assertTrue(entered_clear.wait(3))
                self.assertEqual(self.client.delete(f"/api/chat?project_id={self.project}").status_code, 200)
            finally:
                release_clear.set()
            self.assertEqual(call.result(timeout=5).status_code, 409)
        self.assertEqual(self.client.get(f"/api/chat?project_id={self.project}").json(), [])

        with connect(self.path) as db:
            db.execute(
                "INSERT INTO chat_usage(id,project_id,max_output_tokens,state,dispatched_at,model,provider) VALUES('stale-chat',?,500,'reserved',1,'m','openai')",
                (self.project,),
            )
        audit = inspect_project(self.path, self.project)
        self.assertEqual({c["code"]: c["count"] for c in audit["checks"]}["stale_chat_reservations"], 1)

    def test_chat_rejects_secrets_in_input_history_and_model_output(self):
        self.assertEqual(self.client.post(f"/api/chat?project_id={self.project}", json={"message": "leak " + self.token}).status_code, 422)
        with connect(self.path) as db:
            db.execute(
                "INSERT INTO chat_messages(project_id,role,content,model,actor_role,created_at) VALUES(?, 'user', ?, '', 'owner', 1)",
                (self.project, "legacy secret " + self.token),
            )
        audit = inspect_project(self.path, self.project)
        self.assertGreaterEqual({c["code"]: c["count"] for c in audit["checks"]}["stored_sensitive_content"], 1)

        seen_prompts = []
        with patch("aibotmanh.chat.create_provider") as factory:
            factory.return_value.generate.side_effect = lambda m: (seen_prompts.append(m) or "SAFE CHAT FIXTURE")
            factory.return_value.last_usage = {"prompt_tokens": 5, "completion_tokens": 5}
            ok = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "clean question"})
            self.assertEqual(ok.status_code, 200)
        self.assertNotIn(self.token, json.dumps(seen_prompts))

        with patch("aibotmanh.chat.create_provider") as factory:
            factory.return_value.generate.return_value = "model leaked " + self.token
            factory.return_value.last_usage = {"prompt_tokens": 5, "completion_tokens": 5}
            rejected = self.client.post(f"/api/chat?project_id={self.project}", json={"message": "trigger bad output"})
            self.assertEqual(rejected.status_code, 502)
        history = self.client.get(f"/api/chat?project_id={self.project}").json()
        self.assertFalse(any(self.token in item["content"] and item["role"] == "assistant" for item in history))

    def test_v7_migration_adds_chat_tables_and_preserves_existing_records(self):
        with connect(self.path) as db:
            db.execute("PRAGMA user_version=7")
            db.execute("DROP TABLE chat_usage")
            db.execute("DROP TABLE chat_messages")
            db.execute("INSERT INTO memory(project_id,content) VALUES(?, 'V7 PRESERVED MEMORY')", (self.project,))
        initialize(self.path)
        with connect(self.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertTrue(db.execute("SELECT 1 FROM memory WHERE content='V7 PRESERVED MEMORY'").fetchone())
            self.assertEqual(db.execute("SELECT count(*) FROM chat_messages").fetchone()[0], 0)
