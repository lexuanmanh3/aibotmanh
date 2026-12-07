"""O03 regression over a loopback protocol fixture, separate from stock Gateway smoke."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from aibotmanh.api import create_app
from aibotmanh.openclaw import AGENT_MUTATIONS, REQUIRED_METHODS
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from scripts.backup_database import backup

OWNER = "workspace-owner-fixture-only-credential"
TOKEN = "gateway-fixture-only-credential"
MODEL = "fixture/o03"
USAGE = {"input": 12, "output": 7, "totalTokens": 19}
REPLY = {"role": "assistant", "content": [{"type": "text", "text": "OPENCLAW PROTOCOL FIXTURE"}],
         "provider": "fixture", "model": "o03", "usage": USAGE}
KEY = "o03-request-fixture-001"


class WireFixture:
    def __init__(self):
        self.mode = "ok"
        self.sent = []
        self.active = threading.Event()
        self.complete = threading.Event()
        self.abort = []
        self.targets = {}
        self.connected = 0
        self.reply = REPLY
        self.agents = {}
        self.agent_calls = []
        self.agent_mode = "ok"
        self.agent_ack = threading.Event()
        self.inventory = {}
        self.inventory_calls = []

    def handle(self, ws):
        try:
            self.exchange(ws)
        except ConnectionClosed:
            pass

    def exchange(self, ws):
        self.connected += 1
        ws.send(json.dumps({"type": "event", "event": "connect.challenge"}))
        pending = None
        scopes = []
        for raw in ws:
            req = json.loads(raw)
            params, method = req["params"], req["method"]
            result = {}
            rejected = False
            if method == "connect":
                scopes = params["scopes"]
                rejected = (params["auth"]["token"] != TOKEN
                            or scopes not in (["operator.read", "operator.write"], ["operator.admin"], ["operator.read"]))
                result = {"type": "hello-ok", "protocol": 4,
                          "server": {"version": "2026.12.2"},
                          "features": {"methods": sorted(REQUIRED_METHODS | AGENT_MUTATIONS | self.inventory.keys())},
                          "auth": {"scopes": [] if self.agent_mode == "refuse_scope" else scopes}}
            elif method == "agents.list":
                result = {"agents": [{"id": "main", "workspace": TOKEN}, {"id": "hidden-agent"},
                                     *self.agents.values()]}
            elif method in ("tools.catalog", "skills.status"):
                self.inventory_calls.append((scopes, method, params))
                value = self.inventory[method]
                result = value() if callable(value) else value
            elif method in AGENT_MUTATIONS:
                self.agent_calls.append((scopes, method, params))
                agent_id = params["agentId"]
                if method == "agents.delete":
                    self.agents.pop(agent_id)
                else:
                    self.agents[agent_id] = {"id": agent_id, "name": params["name"],
                                             "model": {"primary": params["model"]}, "workspace": TOKEN}
                self.agent_ack.set()
                if self.agent_mode == "drop_ack":
                    ws.close()
                    return
                if self.agent_mode == "hold":
                    self.complete.wait(5)
                result = {"ok": True, "agentId": agent_id, "agentDir": TOKEN}
            elif method == "sessions.create":
                self.targets[params["key"]] = "physical-" + params["idempotencyKey"]
                result = {"key": params["key"], "sessionId": self.targets[params["key"]],
                          "resolved": {"modelProvider": "fixture", "model": "o03"}, "runStarted": False}
            elif method == "tools.effective":
                groups = [{"tools": [{"id": "fixture-tool"}]}] if self.mode == "tools" else []
                result = {"agentId": "main", "groups": groups}
            elif method == "chat.send":
                self.sent.append(params)
                self.active.set()
                if self.mode.startswith("disconnect"):
                    ws.close()
                    return
                result = {"runId": params["idempotencyKey"], "status": "started"}
            elif method == "chat.abort":
                self.abort.append(params)
                same_peer = pending is not None and params["runId"] == pending["idempotencyKey"]
                if same_peer and self.mode == "cancel_no_ack":
                    ws.send(json.dumps({"type": "event", "event": "chat", "payload": {
                        "sessionKey": pending["sessionKey"], "runId": pending["idempotencyKey"], "state": "aborted",
                    }}))
                    pending = None
                    continue
                result = {"aborted": same_peer, "runIds": [params["runId"]] if same_peer else []}
            elif method == "agent.wait":
                if set(params) != {"runId", "timeoutMs"}:
                    rejected = True
                target = "agent:main:" + params["runId"]
                result = {"runId": params["runId"], "terminalReceipt": {
                              "sessionId": self.targets[target], "runId": params["runId"], "rerouted": False,
                              "successfulToolNames": [],
                          },
                          "status": "timeout" if self.mode in ("timeout", "disconnect_unknown") else "ok"}
            elif method == "chat.history":
                run_id = params["inputRunIds"][0]
                result = {"sessionId": self.targets[params["sessionKey"]], "messages": [
                    {"role": "user", "idempotencyKey": run_id + ":user"},
                    {**self.reply, "__openclaw": {"runId": run_id}},
                ]}
            else:
                rejected = True
            response = {"type": "res", "id": req["id"], "ok": not rejected}
            if rejected:
                response["error"] = {"code": "UNAUTHORIZED", "message": "Private upstream value " + TOKEN}
            else:
                response["payload"] = result
            ws.send(json.dumps(response))
            if method == "chat.abort" and pending:
                # Deliberately send a late success after the same peer has acknowledged abort.
                params, pending = pending, None
            elif method != "chat.send" or self.mode == "timeout":
                continue
            elif self.mode in ("cancel", "cancel_no_ack"):
                pending = params
                continue
            elif self.mode == "hold":
                self.complete.wait(5)
            ws.send(json.dumps({"type": "event", "event": "chat", "payload": {
                "sessionKey": params["sessionKey"], "runId": params["idempotencyKey"],
                "state": "final", "message": self.reply, "usage": USAGE,
            }}))


class OpenClawTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.db"
        self.fixture = WireFixture()
        self.server = serve(self.fixture.handle, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_gateway)
        self.url = f"ws://127.0.0.1:{self.server.socket.getsockname()[1]}"
        env = patch.dict(os.environ, {"APP_TOKEN": OWNER, "OPENCLAW_GATEWAY_TOKEN": TOKEN,
                                      "OPENCLAW_GATEWAY_URL": self.url, "OPENCLAW_TIMEOUT_SECONDS": "1",
                                      "OPENCLAW_AGENT_ADMIN_ENABLED": "0"})
        env.start()
        self.addCleanup(env.stop)
        window = patch("aibotmanh.openclaw.CONNECT_TIMEOUT", 0.5)
        window.start()
        self.addCleanup(window.stop)
        self.client = self.enterContext(TestClient(create_app(self.path)))
        self.owner = {"Authorization": f"Bearer {OWNER}"}
        self.project = self.client.post("/api/projects", headers=self.owner,
                                        json={"name": "O03 SECOND PROJECT"}).json()["id"]
        self.query = "?project_id=1"

    def stop_gateway(self):
        self.server.shutdown()
        self.thread.join(timeout=3)

    def config(self, project=1, **changes):
        return self.client.put(f"/api/openclaw/settings?project_id={project}", headers=self.owner, json={
            "enabled": True, "gateway_url": self.url, "agent_id": "main", "model": MODEL,
            "max_tokens": 64, "attested_text_only": True, **changes,
        })

    def chat(self, message="O03 REQUEST FIXTURE", key=KEY):
        return self.client.post("/api/chat" + self.query, json={"message": message},
                                headers={**self.owner, "Idempotency-Key": key, "X-Chat-Runtime": "openclaw"})

    def get(self, path, project=1):
        return self.client.get(f"{path}?project_id={project}", headers=self.owner)

    def create_agent(self, key=KEY, **changes):
        return self.client.post("/api/openclaw/managed-agents" + self.query,
                                headers={**self.owner, "Idempotency-Key": key},
                                json={"name": "Agent thử nghiệm", "model": MODEL,
                                      "attested_text_only": True, **changes})

    def test_inventory_reads_owned_agent_metadata_with_read_scope_and_redaction(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.inventory = {
            "tools.catalog": {"agentId": "main", "groups": [{"tools": [
                {"id": "read", "source": "core", "description": TOKEN},
                {"id": TOKEN, "source": "core"},
                {"id": "hidden-plugin", "source": "plugin"},
            ]}]},
            "skills.status": {"agentId": "main", "workspaceDir": "/fixture/main", "skills": [
                {"name": "review", "source": "openclaw-workspace", "modelVisible": True,
                 "filePath": "/fixture/main/skills/review/SKILL.md", "primaryEnv": TOKEN},
                {"name": "seo", "source": "agents-skills-project", "modelVisible": False,
                 "filePath": "/fixture/main/.agents/skills/seo/SKILL.md"},
                {"name": "global", "source": "openclaw-managed", "filePath": "/fixture/global/SKILL.md"},
                {"name": "outside", "source": "openclaw-workspace", "filePath": "/fixture/other/skills/SKILL.md"},
            ]},
        }
        result = self.get("/api/openclaw/inventory")
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json(), {
            "agent_id": "main", "gateway_version": "2026.12.2",
            "tools": {"status": "observed", "items": [{"id": "read"}], "limited": True},
            "skills": {"status": "observed", "items": [{"id": "review", "model_visible": True},
                      {"id": "seo", "model_visible": False}], "limited": False},
        })
        self.assertEqual(self.fixture.inventory_calls, [
            (["operator.read"], "tools.catalog", {"agentId": "main", "includePlugins": False}),
            (["operator.read"], "skills.status", {"agentId": "main"}),
        ])

    def test_inventory_refuses_unowned_bindings_and_project_readers_before_socket(self):
        base = "/api/openclaw/inventory"
        self.assertEqual(self.get(base).status_code, 409)
        self.assertEqual(self.config().status_code, 200)
        self.assertEqual(self.config(self.project, enabled=False).status_code, 200)
        self.assertEqual(self.get(base, self.project).status_code, 409)
        reader = self.client.post("/api/projects/1/credentials", headers=self.owner,
                                  json={"role": "reader", "label": "Inventory fixture"}).json()["token"]
        response = self.client.get(base + self.query, headers={"Authorization": "Bearer " + reader})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.fixture.connected, 0)

    def test_inventory_negotiates_optional_methods_and_rejects_wrong_agent_or_scope(self):
        self.assertEqual(self.config().status_code, 200)
        result = self.get("/api/openclaw/inventory").json()
        self.assertEqual((result["tools"]["status"], result["skills"]["status"]), ("unsupported", "unsupported"))
        self.fixture.inventory = {"tools.catalog": {"agentId": "hidden-agent", "groups": []}}
        self.assertEqual(self.get("/api/openclaw/inventory").status_code, 502)
        self.fixture.agent_mode = "refuse_scope"
        self.assertEqual(self.get("/api/openclaw/inventory").status_code, 502)
        self.assertEqual(len(self.fixture.inventory_calls), 1)

    def test_inventory_drops_a_gateway_result_after_binding_changes(self):
        self.assertEqual(self.config().status_code, 200)

        def result_after_update():
            self.assertEqual(self.config(enabled=False).status_code, 200)
            return {"agentId": "main", "groups": []}

        self.fixture.inventory = {"tools.catalog": result_after_update}
        self.assertEqual(self.get("/api/openclaw/inventory").status_code, 409)

    def test_managed_agent_crud_is_owner_only_with_exact_project_and_gateway_scope(self):
        base = "/api/openclaw/managed-agents"
        self.assertEqual(self.create_agent().status_code, 503)
        self.assertEqual(self.fixture.connected, 0)
        with patch.dict(os.environ, {"OPENCLAW_AGENT_ADMIN_ENABLED": "1"}):
            self.assertEqual(self.create_agent(workspace="/tmp/fixture-only").status_code, 422)
            self.assertEqual(self.create_agent(attested_text_only=False).status_code, 422)
            created = self.create_agent()
            self.assertEqual(created.status_code, 201, created.text)
            agent = created.json()
            agent_id = agent["id"]
            self.assertEqual(agent["status"], "ready")
            self.assertNotIn(TOKEN, created.text)
            self.assertEqual(self.fixture.agent_calls, [
                (["operator.admin"], "agents.create",
                 {"name": "Agent thử nghiệm", "model": MODEL, "agentId": agent_id, "onboarding": False}),
            ])
            self.assertEqual(self.create_agent().status_code, 409)
            self.assertEqual(self.get(base, self.project).json()["agents"], [])
            self.assertEqual(self.get(f"{base}/{agent_id}", self.project).status_code, 404)
            live = self.get(f"{base}/{agent_id}")
            self.assertEqual(live.json()["observed"], "matched")
            self.assertNotIn(TOKEN, live.text)
            for role in ("reader", "editor"):
                user = self.client.post("/api/projects/1/credentials", headers=self.owner,
                                        json={"label": "Agent scope fixture", "role": role}).json()
                request = self.client.get(base + self.query, headers={"Authorization": "Bearer " + user["token"]})
                self.assertEqual(request.status_code, 403)
            path = f"{base}/{agent_id}{self.query}"
            edit = {"name": "Updated Fixture Agent", "model": MODEL, "attested_text_only": True,
                    "revision": agent["revision"]}
            self.assertEqual(self.config(self.project, agent_id=agent_id).status_code, 409)
            self.assertEqual(self.config(agent_id=agent_id, model="fixture/wrong").status_code, 409)
            self.assertEqual(self.config(agent_id=agent_id).status_code, 200)
            self.assertEqual(self.client.put(path, headers=self.owner, json=edit).status_code, 409)
            self.assertEqual(self.config(enabled=False, agent_id=agent_id).status_code, 200)
            with patch.dict(os.environ, {"OPENCLAW_GATEWAY_TOKEN": "invalid-gateway-fixture-token"}):
                self.assertEqual(self.client.put(path, headers=self.owner, json=edit).status_code, 502)
            agent = self.get(base).json()["agents"][0]
            self.assertEqual((agent["status"], agent["name"]), ("ready", "Agent thử nghiệm"))
            self.assertEqual(self.client.put(path, headers=self.owner, json=edit).status_code, 409)
            edit["revision"] = agent["revision"]
            changed = self.client.put(path, headers=self.owner, json=edit)
            self.assertEqual(changed.status_code, 200, changed.text)
            deletion = {"revision": changed.json()["revision"], "confirm_agent_id": agent_id}
            self.assertEqual(self.client.request("DELETE", base + "/main" + self.query,
                                                 headers=self.owner, json=deletion).status_code, 404)
            deleted = self.client.request("DELETE", path, headers=self.owner, json=deletion)
            self.assertEqual(deleted.status_code, 200, deleted.text)
            self.assertEqual(deleted.json()["status"], "removed")
            self.assertEqual(self.fixture.agent_calls[-1],
                             (["operator.admin"], "agents.delete", {"agentId": agent_id, "deleteFiles": False}))
            self.assertEqual(self.config(agent_id=agent_id).status_code, 409)
            self.assertEqual(self.get(base).json()["agents"], [])

    def test_managed_agent_lost_ack_requires_exact_read_back_and_no_rpc_replay(self):
        base = "/api/openclaw/managed-agents"
        with patch.dict(os.environ, {"OPENCLAW_AGENT_ADMIN_ENABLED": "1"}):
            self.fixture.agent_mode = "refuse_scope"
            self.assertEqual(self.create_agent().status_code, 502)
            self.assertEqual(self.fixture.agent_calls, [])
            self.assertEqual(self.get(base).json()["agents"], [])
            self.fixture.agent_mode = "drop_ack"
            self.assertEqual(self.create_agent(key=KEY + "-other").status_code, 502)
        agent = self.get(base).json()["agents"][0]
        self.assertEqual(agent["status"], "unknown")
        self.assertEqual(self.config(agent_id=agent["id"]).status_code, 409)
        path = f"{base}/{agent['id']}/reconcile{self.query}"
        self.fixture.agents[agent["id"]]["model"] = {"primary": "fixture/wrong"}
        self.assertEqual(self.client.post(path, headers=self.owner).json()["observed"], "different")
        self.fixture.agents[agent["id"]]["model"] = {"primary": MODEL}
        self.assertEqual(self.client.post(path, headers=self.owner).json()["status"], "ready")
        self.assertEqual(len(self.fixture.agent_calls), 1)

    def test_managed_agent_timeout_does_not_allow_concurrent_binding_or_delete_with_run_history(self):
        base = "/api/openclaw/managed-agents"
        with patch.dict(os.environ, {"OPENCLAW_AGENT_ADMIN_ENABLED": "1"}):
            self.fixture.agent_mode = "hold"
            with patch("aibotmanh.openclaw_agents.RPC_TIMEOUT", 1):
                with ThreadPoolExecutor() as pool:
                    future = pool.submit(self.create_agent)
                    try:
                        self.assertTrue(self.fixture.agent_ack.wait(5))
                        agent = self.get(base).json()["agents"][0]
                        self.assertEqual(agent["status"], "pending")
                        self.assertEqual(self.config(agent_id=agent["id"]).status_code, 409)
                        self.assertEqual(future.result(timeout=5).status_code, 502)
                    finally:
                        self.fixture.complete.set()
            agent_id = agent["id"]
            reconciled = self.client.post(f"{base}/{agent_id}/reconcile{self.query}", headers=self.owner).json()
            self.assertEqual(reconciled["status"], "ready")
            self.assertEqual(len(self.fixture.agent_calls), 1)
            with connect(self.path) as db:
                db.execute("""INSERT INTO openclaw_runs(id,project_id,reservation_id,gateway_url,session_key,status,created_at)
                              VALUES('fixture-history',1,'fixture-reservation',?,?,'succeeded',?)""",
                           (self.url, f"agent:{agent_id}:fixture-history", time.time()))
            response = self.client.request("DELETE", f"{base}/{agent_id}{self.query}", headers=self.owner,
                                           json={"revision": reconciled["revision"], "confirm_agent_id": agent_id})
            self.assertEqual(response.status_code, 409)
            self.assertEqual(len(self.fixture.agent_calls), 1)
        self.assertEqual(self.get("/api/openclaw/sessions").json()[0]["id"], "fixture-history")

    def test_schema_12_migrates_managed_agents_and_preserves_gateway_binding_in_backup(self):
        self.assertEqual(self.config().status_code, 200)
        with connect(self.path) as db:
            db.execute("DROP TABLE openclaw_managed_agents")
            db.execute("PRAGMA user_version=12")
        initialize(self.path)
        initialize(self.path)
        snapshot = self.path.with_name("migration-backup.db")
        backup(self.path, snapshot)
        for path in (self.path, snapshot):
            with connect(path) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("SELECT count(*) FROM openclaw_managed_agents").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT agent_id FROM openclaw_settings").fetchone()[0], "main")

    def test_live_protocol_fixture_chat_context_usage_key_and_private_routes(self):
        self.assertFalse(self.get("/api/openclaw/settings").json()["enabled"])
        self.assertEqual(self.config(attested_text_only=False).status_code, 422)
        self.assertEqual(self.config(gateway_url="wss://bad.invalid:18789").status_code, 422)
        self.assertEqual(self.config().status_code, 200)
        self.assertEqual(self.get("/api/openclaw/agents").json(), [{"id": "main", "model": MODEL}])
        self.client.post("/api/memory", headers=self.owner, json={"project_id": 1, "content": "O03 local memory"})
        self.client.post("/api/memory", headers=self.owner, json={"project_id": self.project, "content": "Private second project"})
        response = self.chat("/reset O03 text only")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["usage"]["completion_tokens"], 7)
        self.assertIn("O03 local memory", self.fixture.sent[0]["message"])
        self.assertNotIn("Private second project", self.fixture.sent[0]["message"])
        self.assertFalse(self.fixture.sent[0]["message"].startswith("/"))
        self.assertIs(self.fixture.sent[0]["deliver"], False)
        self.assertEqual(self.chat(key=KEY).status_code, 409)
        self.assertEqual(len(self.fixture.sent), 1)
        run = self.get("/api/openclaw/sessions").json()[0]["id"]
        with connect(self.path) as db:
            for table in ("issue_bridge_receipts", "issue_bridge_controls", "agent_workflow_results",
                          "agent_workflows", "ai_oauth_attempts", "ai_oauth_tokens", "ai_project_settings"):
                db.execute("DROP TABLE " + table)
            db.execute("PRAGMA user_version=10")
        initialize(self.path)
        initialize(self.path)
        self.assertTrue(self.get("/api/openclaw/settings").json()["enabled"])
        self.assertEqual(self.get("/api/openclaw/sessions").json()[0]["id"], run)
        for method in ("history", "tools"):
            self.assertEqual(self.get(f"/api/openclaw/sessions/{run}/{method}", self.project).status_code, 404)
        self.assertEqual(self.get(f"/api/openclaw/sessions/{run}/tools").json(), {"effective_tool_count": 0})
        self.assertIn("PROTOCOL FIXTURE", self.get(f"/api/openclaw/sessions/{run}/history").json()["assistant_text"])
        self.assertEqual(self.client.delete("/api/chat" + self.query, headers=self.owner).status_code, 200)
        self.assertIsNone(self.get(f"/api/openclaw/sessions/{run}/history").json()["assistant_text"])
        self.assertEqual(self.get("/api/usage").json()[0]["actual_output_tokens"], 7)
        self.assertEqual(self.config(enabled=False).status_code, 200)
        self.assertEqual(self.config(project=self.project).status_code, 409)
        self.assertEqual(self.chat().status_code, 409)

    def test_wrong_token_outage_and_policy_never_dispatch_or_leak(self):
        self.assertEqual(self.config().status_code, 200)
        with patch.dict(os.environ, {"OPENCLAW_GATEWAY_TOKEN": "invalid-fixture-only-credential"}):
            response = self.chat()
            self.assertEqual(response.status_code, 502)
            self.assertIn("xác thực", response.json()["detail"])
            self.assertNotIn(TOKEN, response.json()["detail"])
        self.fixture.mode = "tools"
        response = self.chat()
        self.assertEqual(response.status_code, 502)
        self.assertIn("chỉ sinh văn bản", response.json()["detail"])
        self.stop_gateway()
        response = self.chat()
        self.assertEqual(response.status_code, 502)
        detail = response.json()["detail"]
        # A stopped listener can yield a connection error or a connect timeout, depending on the host.
        self.assertRegex(detail, "Không kết nối được|Gateway hết thời gian chờ")
        self.assertNotIn(TOKEN, detail)
        self.assertFalse(self.fixture.sent)
        self.assertEqual([row["state"] for row in self.get("/api/usage").json()], ["released"] * 3)

    def test_disconnect_reconnect_reconciles_exact_run_without_resending(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.mode = "disconnect_ok"
        response = self.chat()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["usage"]["completion_tokens"], 7)
        self.assertGreaterEqual(self.fixture.connected, 2)
        self.assertEqual(len(self.fixture.sent), 1)

    def test_unresolved_disconnect_and_timeout_keep_conservative_usage(self):
        self.assertEqual(self.config().status_code, 200)
        for mode in ("disconnect_unknown", "timeout"):
            self.fixture.mode = mode
            response = self.chat(key=secrets.token_hex(12))
            self.assertEqual(response.status_code, 502)
            self.assertIn("Chưa xác định", response.text)
        self.assertEqual(len(self.fixture.sent), 2)
        runs = self.get("/api/openclaw/sessions").json()
        self.assertEqual([row["status"] for row in runs], ["unknown", "unknown"])
        self.assertTrue(all(row["state"] == "unknown" for row in self.get("/api/usage").json()))
        self.fixture.mode = "ok"
        response = self.client.post(f"/api/openclaw/sessions/{runs[0]['id']}/reconcile" + self.query, headers=self.owner)
        self.assertEqual(response.json()["run"]["status"], "reconciled")
        self.assertEqual(response.json()["usage"]["completion_tokens"], 7)
        self.assertEqual(len(self.get("/api/chat").json()), 2)

    def test_job_cancel_fences_late_reply_and_uses_bound_ids(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.mode = "cancel"
        task = self.client.post("/api/tasks", headers=self.owner,
                                json={"project_id": 1, "agent": "qa", "request": "O03 QA fixture"}).json()["id"]
        self.assertEqual(self.client.post(f"/api/tasks/{task}/enqueue" + self.query,
                                         headers={**self.owner, "Idempotency-Key": KEY}, json={}).status_code, 202)
        with ThreadPoolExecutor() as pool:
            worker = pool.submit(self.client.post, "/api/worker/run-once" + self.query, headers=self.owner)
            self.assertTrue(self.fixture.active.wait(5))
            cancel = self.client.post(f"/api/tasks/{task}/cancel" + self.query, headers=self.owner)
            self.assertEqual(cancel.json()["openclaw"], {"status": "cancelled", "gateway_aborted": True})
            self.assertIn(worker.result(timeout=10).json()["status"], ("cancelled", "blocked"))
        sent, abort = self.fixture.sent[0], self.fixture.abort[0]
        for key in ("sessionKey", "sessionId"):
            self.assertEqual(sent[key], abort[key])
        self.assertEqual(sent["idempotencyKey"], abort["runId"])
        self.assertEqual(self.get(f"/api/tasks/{task}/artifacts").json(), [])

    def test_scope_budget_and_migration_preserve_existing_data(self):
        self.assertEqual(self.config().status_code, 200)
        reader = self.client.post(f"/api/projects/{self.project}/credentials", headers=self.owner,
                                  json={"label": "fixture", "role": "editor"}).json()
        denied = self.client.get("/api/openclaw/settings" + self.query,
                                 headers={"Authorization": "Bearer " + reader["token"]})
        self.assertEqual(denied.status_code, 404)
        denied = self.client.get(f"/api/openclaw/settings?project_id={self.project}",
                                 headers={"Authorization": "Bearer " + reader["token"]})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.put("/api/projects/1/budget", headers=self.owner,
                                         json={"request_limit": 0, "output_token_limit": 0}).status_code, 200)
        self.assertEqual(self.chat().status_code, 402)
        self.assertFalse(self.fixture.sent)
        with connect(self.path) as db:
            db.execute("DROP TABLE openclaw_runs")
            db.execute("DROP TABLE openclaw_agent_owners")
            db.execute("DROP TABLE openclaw_settings")
            db.execute("PRAGMA user_version=9")
        initialize(self.path)
        initialize(self.path)
        snapshot = self.path.with_name("snapshot.db")
        restored = self.path.with_name("restored.db")
        backup(self.path, snapshot)
        backup(snapshot, restored)
        initialize(restored)
        with connect(restored) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT count(*) FROM projects").fetchone()[0], 2)
        self.assertFalse(self.get("/api/openclaw/settings").json()["enabled"])

    def test_matching_aborted_event_confirms_cancel_even_without_rpc_ack(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.mode = "cancel_no_ack"
        with ThreadPoolExecutor() as pool:
            request = pool.submit(self.chat)
            self.assertTrue(self.fixture.active.wait(5))
            run = self.get("/api/openclaw/sessions").json()[0]["id"]
            path = f"/api/openclaw/sessions/{run}/cancel" + self.query
            self.client.post(path, headers=self.owner)
            self.assertEqual(request.result(timeout=5).status_code, 502)
        result = self.client.post(path, headers=self.owner)
        self.assertEqual(result.json(), {"status": "cancelled", "gateway_aborted": True})
        self.assertEqual(len(self.fixture.abort), 1)
        self.assertEqual([item["role"] for item in self.get("/api/chat").json()], ["user"])

    def test_sync_task_lost_dispatch_requires_explicit_acknowledgment_for_requeue(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.mode = "disconnect_unknown"
        task = self.client.post("/api/tasks", headers=self.owner, json={
            "project_id": 1, "agent": "content", "request": "O03 ambiguous task fixture",
        }).json()["id"]
        base = f"/api/tasks/{task}"
        self.assertEqual(self.client.post(base + "/run" + self.query, headers=self.owner).status_code, 502)
        self.assertEqual(self.get(base).json()["status"], "blocked")
        headers = {**self.owner, "Idempotency-Key": KEY}
        self.assertEqual(self.client.post(base + "/enqueue" + self.query, headers=headers, json={}).status_code, 409)
        self.assertEqual(self.client.post(base + "/enqueue" + self.query, headers=headers,
                                         json={"acknowledge_ambiguous_cost": True}).status_code, 202)
        self.assertEqual(len(self.fixture.sent), 1)

    def test_workflow_content_uses_gateway_with_direct_ai_disconnected(self):
        self.assertEqual(self.config().status_code, 200)
        self.assertEqual(self.client.put("/api/ai-connections" + self.query, headers=self.owner,
                                         json={"mode": "disabled"}).status_code, 200)
        self.fixture.reply = {**REPLY, "content": [{"type": "text", "text": json.dumps({
            "parts": [{"kind": "copy", "text": "A review draft from the OpenClaw protocol fixture."}],
        })}]}
        planned = self.client.post("/api/manager/workflows", headers={**self.owner, "Idempotency-Key": KEY},
                                   json={"project_id": 1, "request": "Viết bài nội dung logistics."})
        self.assertEqual(planned.status_code, 202, planned.text)
        task = planned.json()["task_id"]
        result = self.client.post("/api/worker/run-once" + self.query, headers=self.owner)
        self.assertEqual(result.json()["status"], "review", result.text)
        detail = self.get(f"/api/tasks/{task}").json()
        self.assertEqual(detail["workflow"]["results"]["qa"]["status"], "ready_for_owner_review")
        self.assertIn("OpenClaw protocol fixture", self.get(f"/api/tasks/{task}/artifacts").json()[0]["content"])
        self.assertEqual(len(self.fixture.sent), 1)
        self.assertEqual([(row["provider"], row["actual_output_tokens"]) for row in self.get("/api/usage").json()],
                         [("openclaw", 7)])

    def test_paused_workflow_keeps_gateway_run_available_to_reconcile(self):
        self.assertEqual(self.config().status_code, 200)
        self.fixture.mode = "hold"
        self.fixture.reply = {**REPLY, "content": [{"type": "text", "text": json.dumps({
            "parts": [{"kind": "copy", "text": "Paused OpenClaw protocol fixture."}],
        })}]}
        planned = self.client.post("/api/manager/workflows", headers={**self.owner, "Idempotency-Key": KEY},
                                   json={"project_id": 1, "request": "Viết bài nội dung logistics."})
        self.assertEqual(planned.status_code, 202, planned.text)
        task = planned.json()["task_id"]
        with ThreadPoolExecutor() as pool:
            worker = pool.submit(self.client.post, "/api/worker/run-once" + self.query, headers=self.owner)
            try:
                self.assertTrue(self.fixture.active.wait(5))
                self.assertEqual(self.client.put("/api/projects/1/pause", headers=self.owner,
                                                 json={"paused": True}).status_code, 200)
            finally:
                self.fixture.complete.set()
            self.assertEqual(worker.result(timeout=10).json()["status"], "blocked")
        self.assertEqual(self.get(f"/api/tasks/{task}/artifacts").json(), [])
        run = self.get("/api/openclaw/sessions").json()[0]
        self.assertEqual(run["status"], "unknown")
        receipt = self.client.post(f"/api/openclaw/sessions/{run['id']}/reconcile" + self.query, headers=self.owner)
        self.assertEqual(receipt.json()["run"]["status"], "reconciled")
        self.assertEqual(receipt.json()["usage"]["completion_tokens"], 7)
