"""Owner-approved, text-only OpenClaw transport and project-scoped run references."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import logging
import os
from pathlib import PurePosixPath, PureWindowsPath
import re
import secrets
import socket
import time

from fastapi import HTTPException
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as websocket_connect

from aibotmanh.policy import require_tool, retire, settle, settle_chat
from aibotmanh.providers import ConfigurationError, ProviderError, normalized_usage
from aibotmanh.sensitive import SECRET_NAMES, reject_secrets
from aibotmanh.storage import connect

DEFAULT_URL = "ws://127.0.0.1:18789"
CONNECT_TIMEOUT = 4
INVENTORY_TIMEOUT = 8
INVENTORY_LIMIT = 120
WORKSPACE_SKILL_ROOTS = {"openclaw-workspace": ("skills",), "agents-skills-project": (".agents", "skills")}
REQUIRED_METHODS = {"agents.list", "sessions.create", "chat.send", "chat.history",
                    "chat.abort", "tools.effective", "agent.wait"}
AGENT_MUTATIONS = {"agents.create", "agents.update", "agents.delete"}
LOGGER = logging.Logger("aibotmanh.openclaw.wire")
LOGGER.disabled = True


def request_key(value):
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", value):
        raise HTTPException(422, "OpenClaw requires an Idempotency-Key of 16–80 safe characters")
    reject_secrets(value)
    return value


def endpoint(url):
    # Connect using this exact IP and port. No DNS, proxy, redirects or URL credentials.
    match = re.fullmatch(r"ws://(127\.0\.0\.1|\[::1\]):([1-9][0-9]{0,4})/?", url)
    if not match or int(match[2]) > 65535:
        raise ConfigurationError("Gateway URL must be ws://127.0.0.1:PORT or ws://[::1]:PORT")
    reject_secrets(url)
    return f"ws://{match[1]}:{match[2]}", match[1].strip("[]"), int(match[2])


def credential(url, override=None):
    if override is None:
        try:
            if endpoint(os.getenv("OPENCLAW_GATEWAY_URL", DEFAULT_URL))[0] != url:
                raise ConfigurationError("Gateway URL must match OPENCLAW_GATEWAY_URL")
        except HTTPException:
            raise ConfigurationError("Invalid OPENCLAW_GATEWAY_URL") from None
    token = override if override is not None else os.getenv("OPENCLAW_GATEWAY_TOKEN", "")
    if not re.fullmatch(r"[!-~]{24,512}", token):
        raise ConfigurationError("Configure a dedicated OPENCLAW_GATEWAY_TOKEN")
    try:
        # The Gateway may receive only its own credential, never a workspace/provider token.
        other_tokens = [os.getenv(name, "") for name in SECRET_NAMES if name != "OPENCLAW_GATEWAY_TOKEN"]
        reject_secrets(token, configured=other_tokens)
    except HTTPException:
        raise ConfigurationError("Configure a dedicated OPENCLAW_GATEWAY_TOKEN") from None
    return token


class Gateway:
    def __init__(self, url, token):
        self.url, self.host, self.port = endpoint(url)
        self.token = token

    @contextmanager
    def session(self, deadline=None, *, agent_method=None, inventory=False):
        connect_deadline = time.monotonic() + CONNECT_TIMEOUT
        deadline = min(connect_deadline, deadline) if deadline is not None else connect_deadline
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            with socket.create_connection((self.host, self.port), remaining) as raw:
                with websocket_connect(
                    self.url, sock=raw, proxy=None, compression=None,
                    open_timeout=max(0.01, deadline - time.monotonic()), close_timeout=0.2,
                    max_size=2 * 1024 * 1024, max_queue=16, logger=LOGGER,
                ) as ws:
                    peer = Peer(ws)
                    first = peer.receive(deadline)
                    if first.get("type") != "event" or first.get("event") != "connect.challenge":
                        raise ProviderError(code="gateway_protocol")
                    scopes = ["operator.read", "operator.write"]
                    required_methods = REQUIRED_METHODS
                    if agent_method is not None:
                        if agent_method not in AGENT_MUTATIONS:
                            raise ProviderError(code="gateway_policy")
                        scopes = ["operator.admin"]
                        required_methods = {agent_method}
                    elif inventory:
                        scopes = ["operator.read"]
                        required_methods = {"agents.list"}
                    hello = peer.rpc("connect", {
                        "minProtocol": 4, "maxProtocol": 4,
                        "client": {"id": "gateway-client", "version": "1.0.0",
                                   "platform": "python", "mode": "backend"},
                        "role": "operator", "scopes": scopes,
                        "auth": {"token": self.token},
                    }, deadline)
                    methods = hello.get("features", {}).get("methods", []) if isinstance(hello.get("features"), dict) else []
                    if (hello.get("type") != "hello-ok" or hello.get("protocol") != 4
                            or not isinstance(methods, list) or not all(isinstance(m, str) for m in methods)
                            or not required_methods.issubset(methods)):
                        raise ProviderError(code="gateway_protocol")
                    if agent_method is not None or inventory:
                        auth = hello.get("auth")
                        granted = auth.get("scopes") if isinstance(auth, dict) else None
                        if not isinstance(granted, list) or scopes[0] not in granted:
                            raise ProviderError(code="gateway_auth")
                    peer.methods = frozenset(methods)
                    server = hello.get("server")
                    peer.server_version = server.get("version") if isinstance(server, dict) else None
                    yield peer
        except TimeoutError:
            raise ProviderError(code="gateway_timeout") from None
        except (OSError, WebSocketException, ValueError):
            raise ProviderError(code="gateway_unavailable") from None

    def read(self, method, params, deadline=None):
        # Safe reads can reconnect once. Mutating RPCs are never replayed.
        if deadline is None:
            deadline = time.monotonic() + 2 * CONNECT_TIMEOUT
        for attempt in range(2):
            try:
                with self.session(deadline) as peer:
                    return peer.rpc(method, params, deadline)
            except ProviderError as error:
                if attempt or error.code != "gateway_unavailable" or time.monotonic() >= deadline:
                    raise


class Peer:
    def __init__(self, ws):
        self.ws = ws
        self.terminal = None
        self.run_id = None
        self.session_key = None

    def receive(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        raw = self.ws.recv(timeout=remaining)
        try:
            frame = json.loads(raw) if isinstance(raw, str) else None
        except (ValueError, RecursionError):
            frame = None
        if not isinstance(frame, dict):
            raise ProviderError(code="gateway_protocol")
        return frame

    def observe(self, frame):
        payload = frame.get("payload")
        if (frame.get("event") == "chat" and isinstance(payload, dict) and self.run_id
                and payload.get("runId") == self.run_id and payload.get("sessionKey") == self.session_key
                and payload.get("state") in ("final", "error", "aborted") and not payload.get("yielded")):
            self.terminal = payload

    def rpc(self, method, params, deadline):
        if time.monotonic() >= deadline:
            raise TimeoutError
        request_id = secrets.token_hex(12)
        self.ws.send(json.dumps({"type": "req", "id": request_id, "method": method, "params": params}))
        while True:
            frame = self.receive(deadline)
            if frame.get("type") == "event":
                self.observe(frame)
            if frame.get("type") != "res" or frame.get("id") != request_id:
                continue
            if frame.get("ok") is not True:
                error = frame.get("error")
                code = error.get("code") if isinstance(error, dict) else None
                if method == "connect" or code in ("FORBIDDEN", "NOT_PAIRED", "UNAUTHORIZED"):
                    raise ProviderError(code="gateway_auth")
                raise ProviderError(code="gateway_failed")
            result = frame.get("payload")
            if not isinstance(result, dict):
                raise ProviderError(code="gateway_protocol")
            return result


def gateway_usage(value):
    if not isinstance(value, dict):
        return None
    report = value.get("usageReport")
    if isinstance(report, dict) and report.get("state") != "available":
        return None
    return normalized_usage({
        "prompt_tokens": value.get("input", value.get("prompt_tokens")),
        "completion_tokens": value.get("output", value.get("completion_tokens")),
        "total_tokens": value.get("totalTokens", value.get("total_tokens")),
    })


def assistant_text(message):
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ProviderError(code="gateway_failed")
    if message.get("stopReason") in ("error", "aborted") or message.get("errorMessage"):
        raise ProviderError(code="gateway_failed")
    parts = message.get("content")
    if not isinstance(parts, list) or any(not isinstance(part, dict) for part in parts):
        raise ProviderError(code="gateway_protocol")
    if any(part.get("type") not in ("text", "thinking") for part in parts):
        raise ProviderError(code="gateway_policy")
    reply = "\n".join(part["text"] for part in parts
                      if part.get("type") == "text" and isinstance(part.get("text"), str)).strip()
    try:
        size = len(reply.encode("utf-8"))
    except UnicodeError:
        raise ProviderError(code="gateway_protocol") from None
    if not size or size > 128000:
        raise ProviderError(code="empty_response")
    try:
        reject_secrets(reply)
    except HTTPException:
        raise ProviderError(code="unsafe_output") from None
    return reply


def tool_count(result):
    groups = result.get("groups")
    if not isinstance(groups, list) or any(not isinstance(g, dict) or not isinstance(g.get("tools"), list) for g in groups):
        raise ProviderError(code="gateway_protocol")
    if result.get("notices"):
        raise ProviderError(code="gateway_policy")
    return sum(len(group["tools"]) for group in groups)


def configuration(db, project_id):
    row = db.execute("SELECT * FROM openclaw_settings WHERE project_id=?", (project_id,)).fetchone()
    return dict(row) if row else {
        "project_id": project_id, "revision": None, "enabled": False,
        "gateway_url": default_url(), "agent_id": "", "model": "", "max_tokens": 2000,
    }


def default_url():
    try:
        return endpoint(os.getenv("OPENCLAW_GATEWAY_URL", DEFAULT_URL))[0]
    except (ConfigurationError, HTTPException):
        return DEFAULT_URL


def check_project(db, project_id):
    if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
        raise HTTPException(404, "Project not found")


def status_settings(db, project_id):
    value = configuration(db, project_id)
    try:
        credential(value["gateway_url"])
        configured = True
    except ConfigurationError:
        configured = False
    return {**value, "enabled": bool(value["enabled"]), "token_configured": configured}


def configure(path, project_id, value):
    try:
        url = endpoint(value.gateway_url)[0]
    except ConfigurationError as error:
        raise HTTPException(422, str(error)) from None
    reject_secrets(value.agent_id + "\n" + value.model)
    if value.enabled and not (value.attested_text_only and value.agent_id and value.model):
        raise HTTPException(422, "Confirm the dedicated text-only agent, exact model and output limit")
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        check_project(db, project_id)
        if value.enabled:
            managed = db.execute("SELECT * FROM openclaw_managed_agents WHERE id=?", (value.agent_id,)).fetchone()
            if managed and (managed["project_id"] != project_id or managed["gateway_url"] != url
                            or managed["status"] != "ready" or managed["model"] != value.model):
                raise HTTPException(409, "Managed OpenClaw agent must be ready in this project with its registered model")
            db.execute("INSERT INTO openclaw_agent_owners VALUES(?,?,?) ON CONFLICT DO NOTHING", (url, value.agent_id, project_id))
            actual = db.execute("SELECT project_id FROM openclaw_agent_owners WHERE gateway_url=? AND agent_id=?",
                                (url, value.agent_id)).fetchone()
            if actual["project_id"] != project_id:
                raise HTTPException(409, "Gateway agent is already assigned to another project")
        db.execute("""INSERT INTO openclaw_settings VALUES(?,?,?,?,?,?,?)
                      ON CONFLICT(project_id) DO UPDATE SET revision=excluded.revision,enabled=excluded.enabled,
                      gateway_url=excluded.gateway_url,agent_id=excluded.agent_id,model=excluded.model,
                      max_tokens=excluded.max_tokens""",
                   (project_id, secrets.token_hex(16), value.enabled, url, value.agent_id, value.model, value.max_tokens))
        return status_settings(db, project_id)


def probe(url, token=None):
    url = endpoint(url)[0]
    with Gateway(url, credential(url, token)).session():
        return {"status": "connected", "protocol": 4}


def inventory_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", value):
        return None
    try:
        reject_secrets(value)
    except HTTPException:
        return None
    return value


def workspace_skill(entry, workspace):
    root = WORKSPACE_SKILL_ROOTS.get(entry.get("source")) if isinstance(entry.get("source"), str) else None
    file = entry.get("filePath")
    if root is None or not isinstance(workspace, str) or not isinstance(file, str):
        return False
    path_type = PureWindowsPath if PureWindowsPath(workspace).is_absolute() else PurePosixPath
    directory, skill_file = path_type(workspace), path_type(file)
    return (directory.is_absolute() and skill_file.is_absolute() and skill_file.name == "SKILL.md"
            and ".." not in directory.parts and ".." not in skill_file.parts
            and skill_file.is_relative_to(directory.joinpath(*root)))


def inventory_section(peer, method, params, deadline):
    if method not in peer.methods:
        return {"status": "unsupported", "items": [], "limited": False}
    result = peer.rpc(method, params, deadline)
    if result.get("agentId") != params["agentId"]:
        raise ProviderError(code="gateway_protocol")
    tools = method == "tools.catalog"
    if tools:
        groups = result.get("groups")
        if not isinstance(groups, list) or any(not isinstance(group, dict) or not isinstance(group.get("tools"), list)
                                               for group in groups):
            raise ProviderError(code="gateway_protocol")
        entries = (entry for group in groups for entry in group["tools"])
    else:
        entries = result.get("skills")
        if not isinstance(entries, list):
            raise ProviderError(code="gateway_protocol")
    items = {}
    limited = False
    for entry in entries:
        if not isinstance(entry, dict):
            raise ProviderError(code="gateway_protocol")
        if tools and entry.get("source") != "core":
            continue
        if not tools and not workspace_skill(entry, result.get("workspaceDir")):
            continue
        identifier = inventory_id(entry.get("id" if tools else "name"))
        if identifier is None:
            limited = True
            continue
        if identifier not in items and len(items) == INVENTORY_LIMIT:
            limited = True
            break
        item = {"id": identifier}
        if not tools:
            visible = entry.get("modelVisible")
            item["model_visible"] = visible if isinstance(visible, bool) else None
        items[identifier] = item
    return {"status": "observed", "items": list(items.values()), "limited": limited}


def inventory_binding(db, project_id):
    check_project(db, project_id)
    config = configuration(db, project_id)
    binding = db.execute("""SELECT project_id FROM openclaw_agent_owners WHERE gateway_url=? AND agent_id=?""",
                         (config["gateway_url"], config["agent_id"])).fetchone()
    if not binding or binding["project_id"] != project_id:
        raise HTTPException(409, "Chưa có agent OpenClaw đã gán cho dự án này.")
    return config


def project_inventory(path, project_id):
    with connect(path) as db:
        config = inventory_binding(db, project_id)
    agent_id = config["agent_id"]
    url = config["gateway_url"]
    gateway = Gateway(url, credential(url))
    deadline = time.monotonic() + INVENTORY_TIMEOUT
    with gateway.session(deadline, inventory=True) as peer:
        agents = peer.rpc("agents.list", {}, deadline).get("agents")
        if not isinstance(agents, list):
            raise ProviderError(code="gateway_protocol")
        if not any(isinstance(agent, dict) and agent.get("id") == agent_id for agent in agents):
            raise HTTPException(409, "Gateway không còn agent đã gán cho dự án này.")
        tools = inventory_section(peer, "tools.catalog", {"agentId": agent_id, "includePlugins": False}, deadline)
        skills = inventory_section(peer, "skills.status", {"agentId": agent_id}, deadline)
        version = inventory_id(peer.server_version)
    with connect(path) as db:
        current = inventory_binding(db, project_id)
    if current["revision"] != config["revision"]:
        raise HTTPException(409, "Cấu hình OpenClaw đã đổi. Hãy tải lại danh mục.")
    return {"agent_id": agent_id, "gateway_version": version, "tools": tools, "skills": skills}


@dataclass(frozen=True)
class Settings:
    model: str
    max_tokens: int
    provider: str = "openclaw"
    credentials: tuple[str, ...] = ()


class OpenClawProvider:
    def __init__(self, path, project_id, config, cap):
        self.path = path
        self.project_id = project_id
        self.config = config
        self.settings = Settings(config["model"], min(config["max_tokens"], cap))
        if config["max_tokens"] > cap:
            raise ConfigurationError("Gateway output limit exceeds this agent's output limit")
        self.gateway = Gateway(config["gateway_url"], credential(config["gateway_url"]))
        try:
            self.timeout = int(os.getenv("OPENCLAW_TIMEOUT_SECONDS", "60"))
            if not 1 <= self.timeout <= 180:
                raise ValueError
        except ValueError:
            raise ConfigurationError("Invalid OPENCLAW_TIMEOUT_SECONDS (1–180)") from None
        self.last_usage = None
        self.dispatched = False

    def claim(self, db, reservation_id, task_id=None, request_key=None):
        if request_key is not None and db.execute(
            "SELECT 1 FROM openclaw_runs WHERE project_id=? AND request_key=?", (self.project_id, request_key),
        ).fetchone():
            raise HTTPException(409, "OpenClaw chat request already exists; check project history")
        self.run_id = "abm-" + secrets.token_hex(16)
        self.session_key = f"agent:{self.config['agent_id']}:{self.run_id}"
        db.execute("""INSERT INTO openclaw_runs(id,project_id,task_id,reservation_id,request_key,gateway_url,session_key,status,created_at)
                      VALUES(?,?,?,?,?,?,?,'preparing',?)""",
                   (self.run_id, self.project_id, task_id, reservation_id, request_key,
                    self.gateway.url, self.session_key, time.time()))

    def generate(self, messages, before_dispatch):
        try:
            with self.gateway.session() as peer:
                deadline = time.monotonic() + 2 * CONNECT_TIMEOUT
                created = peer.rpc("sessions.create", {
                    "key": self.session_key, "agentId": self.config["agent_id"],
                    "model": self.settings.model, "idempotencyKey": self.run_id, "agentRuntime": "openclaw",
                }, deadline)
                self.session_id = created.get("sessionId")
                if created.get("key") != self.session_key or not valid_ref(self.session_id):
                    raise ProviderError(code="gateway_protocol")
                resolved = created.get("resolved")
                provider_name, model_name = self.settings.model.split("/", 1)
                if (not isinstance(resolved, dict) or resolved.get("modelProvider") != provider_name
                        or resolved.get("model") != model_name or created.get("runStarted") is not False):
                    raise ProviderError(code="gateway_policy")
                preview = peer.rpc("tools.effective", {"sessionKey": self.session_key}, deadline)
                if preview.get("agentId") != self.config["agent_id"] or tool_count(preview):
                    raise ProviderError(code="gateway_policy")
                self._dispatch(before_dispatch)
                target = self.target()
                peer.run_id, peer.session_key = self.run_id, self.session_key
                try:
                    ack = peer.rpc("chat.send", {
                        **target, "idempotencyKey": self.run_id, "deliver": False,
                        "timeoutMs": self.timeout * 1000,
                        "message": messages[0]["content"] + "\n\nDữ liệu đầu vào (JSON):\n" + messages[1]["content"],
                    }, time.monotonic() + CONNECT_TIMEOUT)
                except TimeoutError:
                    if self._status() == "cancel_requested":
                        self._cancel_active(peer)
                    raise
                if ack.get("runId") != self.run_id:
                    raise ProviderError(code="gateway_protocol")
                final = self._wait_for_terminal(peer)
                self.last_usage = gateway_usage(final.get("usage"))
                if final["state"] == "aborted":
                    confirm_cancel(self.path, self.project_id, self.run_id)
                    raise ProviderError(code="gateway_cancelled")
                if final["state"] == "error":
                    raise ProviderError(code="gateway_failed")
                reply, usage = self._result(final.get("message"), self.last_usage)
                if usage is None or "completion_tokens" not in usage:
                    try:
                        raw = peer.rpc("chat.history", history_params(target, self.run_id),
                                       time.monotonic() + CONNECT_TIMEOUT)
                        recorded = matched_history(raw, self.session_id, self.run_id)
                    except (ProviderError, TimeoutError, WebSocketException, OSError):
                        pass
                    else:
                        _, usage = self._result(recorded, usage)
                self.last_usage = usage
                return reply
        except ProviderError as error:
            if not self.dispatched or error.code not in ("gateway_timeout", "gateway_unavailable", "gateway_protocol"):
                raise
            return self._recover_result()

    def _dispatch(self, before_dispatch):
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            if configuration(db, self.project_id)["revision"] != self.config["revision"]:
                raise HTTPException(409, "OpenClaw settings changed before dispatch")
            require_tool(db, self.project_id, "draft.generate")
            if db.execute("""UPDATE openclaw_runs SET status='dispatched',session_id=?
                             WHERE id=? AND status='preparing'""", (self.session_id, self.run_id)).rowcount != 1:
                raise ProviderError(code="gateway_cancelled")
            before_dispatch(db)
        self.dispatched = True

    def _result(self, message, usage):
        if not isinstance(message, dict):
            raise ProviderError(code="gateway_protocol")
        provider, model = self.settings.model.split("/", 1)
        if ((message.get("provider") and message["provider"] != provider)
                or (message.get("model") and message["model"] != model)):
            raise ProviderError(code="gateway_policy")
        if usage is None or "completion_tokens" not in usage:
            usage = gateway_usage(message.get("usage"))
        self.last_usage = usage
        return assistant_text(message), usage

    def target(self):
        return {"sessionKey": self.session_key, "sessionId": self.session_id}

    def _status(self):
        with connect(self.path) as db:
            return find_run(db, self.project_id, self.run_id)["status"]

    def _wait_for_terminal(self, peer):
        deadline = time.monotonic() + self.timeout + CONNECT_TIMEOUT
        next_check = time.monotonic()
        while not peer.terminal:
            now = time.monotonic()
            if now >= deadline:
                raise TimeoutError
            if now >= next_check:
                status = self._status()
                if status == "cancel_requested":
                    # The submitting WebSocket is authorized to abort its run even with no admin scope.
                    self._cancel_active(peer)
                if status == "cancelled":
                    raise ProviderError(code="gateway_cancelled")
                next_check = now + 0.25
            try:
                frame = peer.receive(min(deadline, next_check))
            except TimeoutError:
                continue
            if frame.get("type") == "event":
                peer.observe(frame)
        return peer.terminal

    def _cancel_active(self, peer):
        try:
            acknowledged = abort_on_peer(peer, self.target(), self.run_id)
        except (ProviderError, TimeoutError, WebSocketException, OSError):
            acknowledged = False
        if acknowledged or (peer.terminal and peer.terminal["state"] == "aborted"):
            confirm_cancel(self.path, self.project_id, self.run_id)
        raise ProviderError(code="gateway_cancelled")

    def _recover_result(self):
        if self._status() in ("cancel_requested", "cancelled"):
            raise ProviderError(code="gateway_cancelled")
        try:
            message, usage = reconcile(self.gateway, self.target(), self.run_id)
        except ProviderError as error:
            if error.code == "gateway_failed":
                raise
            raise ProviderError(code="gateway_unknown") from None
        reply, self.last_usage = self._result(message, usage)
        return reply

    def finish(self, db, error=None):
        if error is None:
            return db.execute("""UPDATE openclaw_runs SET status='succeeded' WHERE id=? AND status='dispatched'""",
                              (self.run_id,)).rowcount == 1
        code = getattr(error, "code", None)
        state = {"gateway_unknown": "unknown", "gateway_cancelled": "cancelled"}.get(code, "failed")
        if self.dispatched and not isinstance(error, ProviderError):
            state = "unknown"
        db.execute("""UPDATE openclaw_runs SET status=? WHERE id=? AND status IN ('preparing','dispatched')""",
                   (state, self.run_id))
        if not self.dispatched:
            db.execute("UPDATE openclaw_runs SET request_key=NULL WHERE id=? AND status='failed'", (self.run_id,))
        return False


def valid_ref(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[\w-]{1,128}", value, re.ASCII))


def find_run(db, project_id, run_id):
    row = db.execute("SELECT * FROM openclaw_runs WHERE project_id=? AND id=?", (project_id, run_id)).fetchone()
    if not row:
        raise HTTPException(404, "OpenClaw run not found in project")
    return row


def history_params(target, run_id):
    # Gateway 2026.12.2 accepts a physical sessionId here only with an explicit messageId.
    return {"sessionKey": target["sessionKey"], "inputRunIds": [run_id], "limit": 12, "maxBytes": 200000}


def matched_history(history, session_id, run_id):
    # Match both transcript rows to the exact submitted turn, including after a socket loss.
    if history.get("sessionId") != session_id:
        raise ProviderError(code="gateway_protocol")
    messages = history.get("messages")
    if not isinstance(messages, list) or any(not isinstance(message, dict) for message in messages):
        raise ProviderError(code="gateway_protocol")
    inputs = [m for m in messages if m.get("role") == "user"]
    replies = [m for m in messages if m.get("role") == "assistant"]
    if (len(inputs) != 1 or inputs[0].get("idempotencyKey") != run_id + ":user"
            or len(replies) != 1 or not isinstance(replies[0].get("__openclaw"), dict)
            or replies[0]["__openclaw"].get("runId") != run_id):
        raise ProviderError(code="gateway_protocol")
    return replies[0]


def reconcile(gateway, target, run_id):
    result = gateway.read("agent.wait", {"runId": run_id, "timeoutMs": 1000})
    if result.get("runId") != run_id:
        raise ProviderError(code="gateway_protocol")
    if result.get("status") == "error":
        raise ProviderError(code="gateway_failed")
    if result.get("status") != "ok":
        raise ProviderError(code="gateway_unknown")
    receipt = result.get("terminalReceipt")
    if (not isinstance(receipt, dict) or receipt.get("sessionId") != target["sessionId"]
            or receipt.get("runId") != run_id or receipt.get("rerouted") is not False
            or receipt.get("successfulToolNames") != []):
        raise ProviderError(code="gateway_policy")
    raw = gateway.read("chat.history", history_params(target, run_id))
    message = matched_history(raw, target["sessionId"], run_id)
    return message, gateway_usage(message.get("usage"))


def gateway_for_row(row):
    url = row["gateway_url"]
    return Gateway(url, credential(url))


def abort_on_peer(peer, target, run_id):
    answer = peer.rpc("chat.abort", {**target, "runId": run_id}, time.monotonic() + CONNECT_TIMEOUT)
    ids = answer.get("runIds")
    return answer.get("aborted") is True and isinstance(ids, list) and run_id in ids


def confirm_cancel(path, project_id, run_id):
    with connect(path) as db:
        db.execute("""UPDATE openclaw_runs SET status='cancelled' WHERE project_id=? AND id=?
                   AND status='cancel_requested'""", (project_id, run_id))


def cancel_run(path, project_id, run_id):
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = find_run(db, project_id, run_id)
        if row["status"] == "preparing":
            db.execute("UPDATE openclaw_runs SET status='cancelled' WHERE id=?", (run_id,))
            if row["task_id"] is None:
                db.execute("UPDATE chat_usage SET state='released' WHERE id=? AND state='reserved'",
                           (row["reservation_id"],))
            else:
                retire(db, row["reservation_id"])
            return {"status": "cancelled", "gateway_aborted": False}
        if row["status"] not in ("dispatched", "unknown", "cancel_requested"):
            confirmed = bool(row["session_id"]) if row["status"] == "cancelled" else None
            return {"status": row["status"], "gateway_aborted": confirmed}
        db.execute("UPDATE openclaw_runs SET status='cancel_requested' WHERE id=?", (run_id,))
        if row["task_id"] is None:
            settle_chat(db, row["reservation_id"])
        else:
            retire(db, row["reservation_id"])
    # Let the submitting connection issue the abort. This also works across API/worker processes.
    deadline = time.monotonic() + CONNECT_TIMEOUT
    while time.monotonic() < deadline:
        with connect(path) as db:
            if find_run(db, project_id, run_id)["status"] == "cancelled":
                return {"status": "cancelled", "gateway_aborted": True}
        time.sleep(0.05)
    return {"status": "cancel_requested", "gateway_aborted": False}


def public_run(row):
    return {key: row[key] for key in ("id", "task_id", "status", "created_at")}


def retire_run(db, reservation_id):
    db.execute("""UPDATE openclaw_runs SET status=CASE WHEN status='dispatched' THEN 'unknown' ELSE 'failed' END
               WHERE reservation_id=? AND status IN ('preparing','dispatched')""", (reservation_id,))


def run_history(path, project_id, run_id, *, settle_usage=False):
    with connect(path) as db:
        row = find_run(db, project_id, run_id)
    if not row["session_id"]:
        raise HTTPException(409, "OpenClaw run has no dispatched session")
    target = {"sessionKey": row["session_key"], "sessionId": row["session_id"]}
    message, usage = reconcile(gateway_for_row(row), target, run_id)
    reply = assistant_text(message)
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = find_run(db, project_id, run_id)
        if settle_usage and usage is not None and "completion_tokens" in usage:
            if row["task_id"] is None:
                settle_chat(db, row["reservation_id"], usage)
            else:
                settle(db, row["reservation_id"], usage)
        if settle_usage:
            db.execute("UPDATE openclaw_runs SET status='reconciled' WHERE id=? AND status='unknown'", (run_id,))
            row = find_run(db, project_id, run_id)
    return {"run": public_run(row), "assistant_text": None if row["history_cleared"] else reply,
            "usage": usage, "gateway_completed": True}
