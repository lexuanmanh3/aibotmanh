"""Project-owned Gateway agent configuration. No agent execution or arbitrary RPC."""

import os
import secrets
import time
import unicodedata

from fastapi import HTTPException

from aibotmanh import openclaw
from aibotmanh.providers import ConfigurationError, ProviderError
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import connect

RPC_TIMEOUT = 12
RECOVERY_DELAY = 30
ACTIVE_RUNS = ("preparing", "dispatched", "cancel_requested", "unknown")


def admin_enabled():
    return os.getenv("OPENCLAW_AGENT_ADMIN_ENABLED") == "1"


def presentation(row, config, db):
    active = bool(config["enabled"] and config["agent_id"] == row["id"]
                  and config["gateway_url"] == row["gateway_url"])
    return {
        **{key: row[key] for key in ("id", "name", "model", "gateway_url", "operation", "status", "revision")},
        "bound": active,
        "has_history": has_runs(db, row),
        "can_reconcile": row["status"] == "unknown" or (
            row["status"] == "pending" and time.time() - row["updated_at"] >= RECOVERY_DELAY
        ),
    }


def has_runs(db, row, active_only=False):
    prefix = f"agent:{row['id']}:"
    query = """SELECT 1 FROM openclaw_runs WHERE project_id=? AND gateway_url=?
               AND substr(session_key,1,?)=?"""
    parameters = (row["project_id"], row["gateway_url"], len(prefix), prefix)
    if active_only:
        query += " AND status IN (?,?,?,?)"
        parameters += ACTIVE_RUNS
    return db.execute(query + " LIMIT 1", parameters).fetchone() is not None


def roster(path, project):
    with connect(path) as db:
        openclaw.check_project(db, project)
        config = openclaw.configuration(db, project)
        rows = db.execute("""SELECT * FROM openclaw_managed_agents WHERE project_id=? AND status!='removed'
                             ORDER BY updated_at DESC, id""", (project,))
        return {"admin_enabled": admin_enabled(), "agents": [presentation(row, config, db) for row in rows]}


def owned(db, project, agent_id):
    openclaw.check_project(db, project)
    row = db.execute("SELECT * FROM openclaw_managed_agents WHERE project_id=? AND id=?",
                     (project, agent_id)).fetchone()
    if row is None or row["status"] == "removed":
        raise HTTPException(404, "Managed agent not found in this project")
    return row


def gateway(url):
    return openclaw.Gateway(url, openclaw.credential(url))


def exact_agent(client, agent_id):
    agents = client.read("agents.list", {}).get("agents")
    if not isinstance(agents, list) or any(not isinstance(agent, dict) or not isinstance(agent.get("id"), str)
                                           for agent in agents):
        raise ProviderError(code="gateway_protocol")
    matches = [agent for agent in agents if agent["id"] == agent_id]
    if len(matches) > 1:
        raise ProviderError(code="gateway_protocol")
    return matches[0] if matches else None


def matches_spec(agent, row):
    model = agent.get("model") if agent else None
    return (isinstance(model, dict) and model.get("primary") == row["model"]
            and agent.get("name") == row["name"])


def inspect_agent(path, project, agent_id):
    with connect(path) as db:
        row = owned(db, project, agent_id)
        result = presentation(row, openclaw.configuration(db, project), db)
    agent = exact_agent(gateway(row["gateway_url"]), agent_id)
    observed = "matched" if matches_spec(agent, row) else ("absent" if agent is None else "different")
    return {**result, "observed": observed}


def finish(path, row, status, spec=None):
    spec = row if spec is None else spec
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        result = db.execute("""UPDATE openclaw_managed_agents SET status=?, revision=?, updated_at=?,
                               name=?, model=?, operation=?
                               WHERE id=? AND project_id=? AND revision=? RETURNING *""",
                            (status, secrets.token_hex(16), time.time(),
                             spec["name"], spec["model"], spec["operation"],
                             row["id"], row["project_id"], row["revision"])).fetchone()
        if result is None:
            raise HTTPException(409, "Managed agent state changed; refresh the list")
        return presentation(result, openclaw.configuration(db, row["project_id"]), db)


def validate_spec(value):
    reject_secrets(value.name + "\n" + value.model)
    if any(unicodedata.category(char)[0] not in "LMN" and char not in " _-." for char in value.name):
        raise HTTPException(422, "Use letters, numbers, spaces, dots, hyphens or underscores in the agent name")
    if any(part in ("", ".", "..") for part in value.model.split("/")):
        raise HTTPException(422, "Use an exact Gateway provider/model")


def mutate(path, project, operation, value, agent_id=None, key=None):
    if not admin_enabled():
        raise ConfigurationError("Enable OPENCLAW_AGENT_ADMIN_ENABLED on the dedicated text-only Gateway host")
    if operation != "delete":
        validate_spec(value)
    deadline = time.monotonic() + RPC_TIMEOUT
    previous = None
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        openclaw.check_project(db, project)
        config = openclaw.configuration(db, project)
        revision, now = secrets.token_hex(16), time.time()
        if operation == "create":
            key = openclaw.request_key(key)
            if db.execute("SELECT 1 FROM openclaw_managed_agents WHERE project_id=? AND request_key=?",
                          (project, key)).fetchone():
                raise HTTPException(409, "Create request already recorded; refresh the managed agent list")
            agent_id = f"abm-p{project}-{secrets.token_hex(10)}"
            url = config["gateway_url"]
            client = gateway(url)
            db.execute("INSERT INTO openclaw_agent_owners VALUES(?,?,?)", (url, agent_id, project))
            row = db.execute("""INSERT INTO openclaw_managed_agents
                                VALUES(?,?,?,?,?,?,'create','pending',?,?) RETURNING *""",
                             (agent_id, project, url, key, value.name, value.model, revision, now)).fetchone()
        else:
            current = owned(db, project, agent_id)
            previous = current
            if current["status"] != "ready" or value.revision != current["revision"]:
                raise HTTPException(409, "Refresh the managed agent list before making changes")
            if config["enabled"] and config["agent_id"] == agent_id:
                raise HTTPException(409, "Disable the OpenClaw binding before changing this agent")
            if operation == "delete" and value.confirm_agent_id != agent_id:
                raise HTTPException(422, "Confirm the exact managed agent ID")
            if has_runs(db, current, active_only=operation == "update"):
                raise HTTPException(409, "OpenClaw run history or active runs protect this agent")
            client = gateway(current["gateway_url"])
            name, model = (current["name"], current["model"]) if operation == "delete" else (value.name, value.model)
            row = db.execute("""UPDATE openclaw_managed_agents SET name=?, model=?, operation=?,
                                status='pending', revision=?, updated_at=? WHERE id=? RETURNING *""",
                             (name, model, operation, revision, now, agent_id)).fetchone()
    method = "agents." + operation
    params = {"agentId": agent_id}
    if operation == "delete":
        params["deleteFiles"] = False
    else:
        params.update(name=row["name"], model=row["model"])
        if operation == "create":
            params["onboarding"] = False
    started = False
    try:
        with client.session(deadline, agent_method=method) as peer:
            started = True
            result = peer.rpc(method, params, deadline)
        if (result.get("ok") is not True or result.get("agentId") != agent_id
                or result.get("purgeFailed") or result.get("failed")):
            raise ProviderError(code="gateway_protocol")
    except ProviderError:
        if started:
            finish(path, row, "unknown")
        else:
            finish(path, row, "removed" if previous is None else "ready", previous)
        raise
    return finish(path, row, "removed" if operation == "delete" else "ready")


def reconcile(path, project, agent_id):
    with connect(path) as db:
        row = owned(db, project, agent_id)
        result = presentation(row, openclaw.configuration(db, project), db)
    if not result["can_reconcile"]:
        raise HTTPException(409, "No completed or overdue Gateway operation to reconcile")
    agent = exact_agent(gateway(row["gateway_url"]), agent_id)
    if row["operation"] == "delete" and agent is None:
        return finish(path, row, "removed")
    if row["operation"] != "delete" and matches_spec(agent, row):
        return finish(path, row, "ready")
    return {**result, "observed": "absent" if agent is None else "different"}
