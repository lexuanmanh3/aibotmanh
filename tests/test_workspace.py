import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from fastapi import HTTPException
from aibotmanh.api import create_app
from aibotmanh.auth import authenticate
from aibotmanh.providers import ProviderError
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "workspace.db"
        self.token = "test-only-token-" + "a" * 32
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_", "APP_TOKEN"))}
        env.update(APP_TOKEN=self.token, LLM_PROVIDER="openai-compatible", LLM_BASE_URL="http://127.0.0.1:9999/v1", LLM_MODEL="test-fixture")
        self.env = patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers["Authorization"] = "Bearer " + self.token
        self.project = self.client.get("/api/projects").json()[0]["id"]

    def task(self, request="SEO test fixture", project=None):
        response = self.client.post("/api/tasks", json={"project_id": project or self.project, "request": request})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["id"]

    def url(self, task, action, project=None):
        return f"/api/tasks/{task}/{action}?project_id={project or self.project}"

    def state(self, task):
        with connect(self.path) as connection:
            return dict(connection.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone())

    def review_payload(self, task, action, feedback=''):
        versions = self.client.get(self.url(task, 'artifacts')).json()
        return {'action': action, 'feedback': feedback, 'artifact_version_id': versions[0]['id']}

    def test_import_has_no_database_side_effect(self):
        new_path = Path(self.temp.name) / "not-created" / "new.db"
        env = dict(os.environ, DB_PATH=str(new_path))
        result = subprocess.run([sys.executable, "-c", "import app"], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(new_path.parent.exists())

    def test_model_metadata_secret_is_not_exposed_or_reserved(self):
        task=self.task()
        with patch.dict(os.environ,{'LLM_MODEL':self.token}):
            response=self.client.get(f'/api/settings?project_id={self.project}')
            self.assertFalse(response.json()['provider']['configured'])
            self.assertNotIn(self.token,response.text)
            self.assertEqual(self.client.post(self.url(task,'run')).status_code,503)
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM usage_reservations').fetchone()[0],0)
            db.execute("INSERT INTO usage_reservations(id,project_id,task_id,max_output_tokens,state,model,provider) VALUES('legacy-metadata',?,?,10,'unknown',?,'openai')",(self.project,task,self.token))
        response=self.client.get(f'/api/usage?project_id={self.project}')
        self.assertNotIn(self.token,response.text)
        self.assertEqual(response.json()[0]['model'],'[redacted]')

    def test_secret_review_legacy_prompt_and_model_output_are_blocked(self):
        task = self.task()
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.return_value = 'DRAFT TEST FIXTURE ONLY'
            self.assertEqual(self.client.post(self.url(task,'run')).status_code,200)
            for field in ('feedback','destination'):
                value = self.review_payload(task,'revise','revise test')
                value[field] = self.token
                self.assertEqual(self.client.post(self.url(task,'review'),json=value).status_code,422)
            self.assertEqual(self.client.post(self.url(task,'review'),json=self.review_payload(task,'revise','safe revision')).status_code,200)
            with connect(self.path) as connection:
                connection.execute('UPDATE task_reviews SET feedback=? WHERE task_id=?',(self.token,task))
            factory.return_value.generate.reset_mock()
            self.assertEqual(self.client.post(self.url(task,'run')).status_code,422)
            factory.return_value.generate.assert_not_called()
            self.assertEqual(self.state(task)['status'],'revision')
            with connect(self.path) as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM usage_reservations').fetchone()[0],1)
                connection.execute("UPDATE task_reviews SET feedback='safe legacy fixture' WHERE task_id=?",(task,))
            factory.return_value.generate.return_value = self.token
            response = self.client.post(self.url(task,'run'))
            self.assertEqual(response.status_code,502)
            self.assertNotIn(self.token,response.text)
            self.assertEqual(self.state(task)['status'],'failed')
            self.assertNotEqual(self.state(task)['result'],self.token)

    def test_sqlite_id_overflow_and_invalid_dependencies_return_422(self):
        task = self.task()
        for value in (0,-1,2**80):
            self.assertEqual(self.client.get('/api/tasks',params={'project_id':value}).status_code,422)
            self.assertEqual(self.client.get(f'/api/tasks/{value}?project_id={self.project}').status_code,422)
            self.assertEqual(self.client.get(f'/api/projects/{value}/credentials').status_code,422)
            self.assertEqual(self.client.post('/api/tasks',json={'project_id':value,'request':'fixture'}).status_code,422)
            self.assertEqual(self.client.put(self.url(task,'dependencies'),json={'task_ids':[value]}).status_code,422)
        self.assertEqual(self.client.get('/api/tasks',params={'project_id':self.project,'offset':2**80}).status_code,422)

    def test_invalid_json_errors_never_reflect_secrets_or_nonfinite_values(self):
        for value in ('1e309','NaN','-Infinity'):
            response=self.client.post(f'/api/knowledge?project_id={self.project}',content='{"title":"TEST","content":"TEST","source_label":"TEST","expires_at":'+value+'}',headers={'Content-Type':'application/json'})
            self.assertEqual(response.status_code,422)
        response=self.client.post('/api/tasks',json={'project_id':self.project,'request':'','extra':self.token})
        self.assertEqual(response.status_code,422)
        self.assertNotIn(self.token,response.text)

    def test_auth_fails_closed_and_unicode_does_not_crash(self):
        self.assertEqual(self.client.get("/api/projects", headers={"Authorization": "wrong"}).status_code, 401)
        # httpx disallows non-ASCII headers on the wire; exercise the ASGI dependency directly.
        with self.assertRaises(HTTPException) as raised:
            from starlette.requests import Request
            authenticate(Request({"type": "http", "app": self.client.app}), "Bearer tiếng-Việt")
        self.assertEqual(raised.exception.status_code, 401)
        with patch.dict(os.environ, {"APP_TOKEN": "short"}):
            self.assertEqual(self.client.get("/api/projects").status_code, 503)
        with patch.dict(os.environ, {"APP_TOKEN": ""}):
            self.assertEqual(self.client.get("/api/projects").status_code, 503)
        self.assertEqual(self.client.get("/health", headers={"Authorization": ""}).status_code, 200)

    def test_every_private_route_requires_auth(self):
        task = self.task()
        for method, path, body in [
            ("GET", "/api/projects", None), ("POST", "/api/projects", {"name": "forbidden"}),
            ("GET", "/api/agents", None), ("GET", f"/api/tasks?project_id={self.project}", None),
            ("POST", "/api/tasks", {"project_id": self.project, "request": "forbidden"}),
            ("GET", f"/api/memory?project_id={self.project}", None),
            ("POST", "/api/memory", {"project_id": self.project, "content": "forbidden"}),
            ("POST", self.url(task, "run"), {}), ("POST", self.url(task, "recover"), {}),
            ("POST", self.url(task, "review"), {"action": "approve"}), ("GET", self.url(task, "events"), None),
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.client.request(method, path, json=body, headers={"Authorization": ""}).status_code, 401)

    def test_whitespace_extra_fields_and_invalid_ids_rejected(self):
        for path, body in [("projects", {"name": "   "}), ("tasks", {"project_id": self.project, "request": " \n "}),
                           ("memory", {"project_id": self.project, "content": "\t"}),
                           ("projects", {"name": "ok", "unexpected": "value"}),
                           ("tasks", {"project_id": 0, "request": "fixture"})]:
            with self.subTest(path=path):
                self.assertEqual(self.client.post("/api/" + path, json=body).status_code, 422)
        self.assertEqual(self.client.post("/api/projects", json={"name": " VIMICRO "}).status_code, 409)

    def test_project_scoping_and_missing_projects(self):
        other = self.client.post("/api/projects", json={"name": "TEST-ONLY"}).json()["id"]
        task = self.task()
        for action in ["run", "recover", "review"]:
            body = {"action": "approve"} if action == "review" else {}
            self.assertEqual(self.client.post(self.url(task, action, other), json=body).status_code, 404)
        self.assertEqual(self.client.get(self.url(task, "events", other)).status_code, 404)
        self.assertEqual(self.client.get(f"/api/tasks?project_id={other}").json(), [])
        self.assertEqual(self.client.get(f"/api/memory?project_id={other}").json(), [])
        for resource in ["tasks", "memory"]:
            self.assertEqual(self.client.get(f"/api/{resource}?project_id=99999").status_code, 404)
        self.assertEqual(self.client.post(f"/api/tasks/{task}/run").status_code, 422)

    def test_pagination_has_limits_and_stable_order(self):
        first, second = self.task(), self.task()
        response = self.client.get(f"/api/tasks?project_id={self.project}&limit=1&offset=1")
        self.assertEqual(response.json()[0]["id"], first)
        self.assertNotIn("run_token", response.json()[0])
        self.assertEqual(self.client.get(f"/api/tasks?project_id={self.project}&limit=101").status_code, 422)

    def test_missing_model_configuration_does_not_claim_task(self):
        task = self.task()
        with patch.dict(os.environ, {"LLM_MODEL": ""}):
            self.assertEqual(self.client.post(self.url(task, "run")).status_code, 503)
        self.assertEqual(self.state(task)["status"], "pending")

    def test_draft_revision_approval_and_memory_is_not_auto_learned(self):
        task = self.task("Original request")
        before = self.client.get(f"/api/memory?project_id={self.project}").json()
        with patch("aibotmanh.tasks.create_provider") as factory:
            factory.return_value.generate.return_value = "TEST FIXTURE ONLY: draft"
            self.assertEqual(self.client.post(self.url(task, "run")).json()["status"], "review")
            self.assertEqual(self.client.post(self.url(task, "run")).status_code, 409)
            self.assertEqual(self.client.post(self.url(task, "review"), json={"action": "revise", "feedback": " "}).status_code, 422)
            self.assertEqual(self.client.post(self.url(task, "review"), json=self.review_payload(task, 'revise', 'Cite verified sources')).json()["status"], "revision")
            self.assertEqual(self.state(task)["request"], "Original request")
            self.assertEqual(self.client.post(self.url(task, "run")).status_code, 200)
            prompt = json.loads(factory.return_value.generate.call_args.args[0][1]["content"])
            self.assertEqual(prompt["reviews_newest_first"][0]["feedback"], "Cite verified sources")
            self.assertEqual(self.client.post(self.url(task, "review"), json=self.review_payload(task, 'approve')).json()["status"], "approved")
            self.assertEqual(self.client.post(self.url(task, "review"), json=self.review_payload(task, 'approve')).status_code, 409)
        self.assertEqual(self.client.get(f"/api/memory?project_id={self.project}").json(), before)
        self.assertEqual(self.state(task)["status"], "approved")
        events = self.client.get(self.url(task, "events")).json()
        self.assertIn("draft_ready", [event["event"] for event in events])

    def test_model_failure_is_sanitized_and_retry_is_manual(self):
        task = self.task()
        with patch("aibotmanh.tasks.create_provider") as factory:
            factory.return_value.generate.side_effect = ProviderError("private-secret-and-prompt")
            response = self.client.post(self.url(task, "run"))
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("private-secret", response.text)
            self.assertEqual(factory.return_value.generate.call_count, 1)
        self.assertEqual(self.state(task)["status"], "failed")
        self.assertIsNone(self.state(task)["run_token"])

    def test_only_one_concurrent_request_calls_provider(self):
        task = self.task()
        entered, release = threading.Event(), threading.Event()
        def generate(messages):
            entered.set()
            if not release.wait(10):
                raise ProviderError("test timeout")
            return "TEST FIXTURE ONLY"
        with patch("aibotmanh.tasks.create_provider") as factory, concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            factory.return_value.generate.side_effect = generate
            first = pool.submit(self.client.post, self.url(task, "run"))
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.client.post(self.url(task, "run")).status_code, 409)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=10).status_code, 200)
            self.assertEqual(factory.return_value.generate.call_count, 1)

    def test_recovery_fences_late_result_and_does_not_retry(self):
        task = self.task()
        def late_result(messages):
            self.assertEqual(self.client.post(self.url(task, "recover")).status_code, 409)
            with connect(self.path) as connection:
                connection.execute("UPDATE tasks SET started_at=? WHERE id=?", (int(time.time()) - 301, task))
            self.assertEqual(self.client.post(self.url(task, "recover")).json()["status"], "failed")
            return "TEST FIXTURE ONLY: must be discarded"
        with patch("aibotmanh.tasks.create_provider") as factory:
            factory.return_value.generate.side_effect = late_result
            self.assertEqual(self.client.post(self.url(task, "run")).status_code, 409)
            self.assertEqual(factory.return_value.generate.call_count, 1)
        self.assertEqual(self.state(task)["status"], "failed")
        self.assertIsNone(self.state(task)["result"])

    def test_provider_context_excludes_other_project_memory(self):
        other = self.client.post("/api/projects", json={"name": "OTHER-TEST-PROJECT"}).json()["id"]
        self.client.post("/api/memory", json={"project_id": other, "content": "OTHER-PROJECT-PRIVATE-TEST"})
        task = self.task()
        with patch("aibotmanh.tasks.create_provider") as factory:
            factory.return_value.generate.return_value = "TEST FIXTURE ONLY"
            self.assertEqual(self.client.post(self.url(task, "run")).status_code, 200)
            self.assertNotIn("OTHER-PROJECT-PRIVATE-TEST", str(factory.return_value.generate.call_args))


class MigrationTests(unittest.TestCase):
    def test_schema_v1_preserves_reviews_and_active_run_during_upgrade(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "v1.db"
            with connect(path) as connection:
                connection.executescript(Path(__file__).with_name("fixtures").joinpath("schema_v0.sql").read_text(encoding="utf-8"))
                connection.execute("ALTER TABLE tasks ADD COLUMN run_token TEXT")
                connection.execute("ALTER TABLE tasks ADD COLUMN started_at INTEGER")
                connection.execute("CREATE TABLE task_reviews(id INTEGER PRIMARY KEY,task_id INTEGER REFERENCES tasks(id),action TEXT,feedback TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
                connection.execute("INSERT INTO projects(name,description) VALUES('VIMICRO','v1 fixture')")
                connection.execute("INSERT INTO tasks(project_id,request,agent,status,result,run_token,started_at) VALUES(1,'v1 fixture','content','running','preserved','fixture-run',123)")
                connection.execute("INSERT INTO task_reviews(task_id,action,feedback) VALUES(1,'revise','preserved feedback')")
                connection.execute("PRAGMA user_version=1")
            initialize(path)
            with connect(path) as connection:
                task = connection.execute("SELECT * FROM tasks WHERE id=1").fetchone()
                self.assertEqual((task['result'], task['run_token'], task['started_at']), ('preserved', 'fixture-run', 123))
                self.assertEqual(connection.execute("SELECT feedback FROM task_reviews").fetchone()[0], 'preserved feedback')
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def test_original_schema_upgrades_without_losing_records(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.db"
            with connect(path) as connection:
                schema = Path(__file__).with_name("fixtures").joinpath("schema_v0.sql").read_text(encoding="utf-8")
                connection.executescript(schema)
                connection.execute("INSERT INTO projects(name,description) VALUES('VIMICRO','legacy test fixture')")
                connection.execute("INSERT INTO memory(project_id,content) VALUES(1,'preserve legacy memory fixture')")
                connection.execute("INSERT INTO tasks(project_id,request,agent,status,result) VALUES(1,?,?,?,?)", ("legacy test", "seo", "running", "preserve test"))
            initialize(path)
            initialize(path)
            with connect(path) as connection:
                row = connection.execute("SELECT * FROM tasks").fetchone()
                self.assertEqual(row["result"], "preserve test")
                self.assertEqual(row["request"], "legacy test")
                self.assertIsNone(row["started_at"])
                self.assertEqual(connection.execute("SELECT count(*) FROM memory").fetchone()[0], 4)
                self.assertEqual(connection.execute("SELECT content FROM memory WHERE id=1").fetchone()[0], "preserve legacy memory fixture")
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_newer_schema_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "future.db"
            with connect(path) as connection:
                connection.execute("PRAGMA user_version=99")
            with self.assertRaises(RuntimeError):
                initialize(path)
