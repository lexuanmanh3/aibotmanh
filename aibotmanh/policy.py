"""Deterministic tool, budget and exact-version approval gates outside the model."""

import hashlib
import secrets
import time

from fastapi import HTTPException

BUILTIN_DEFAULTS = {"draft.generate": True, "draft.accept": True, "external.publish": False,
                    'knowledge.ingest': True, 'knowledge.read': True, 'mcp.read': False}


def tool_permissions(connection, project_id):
    values = {row['tool']: bool(row['enabled']) for row in connection.execute(
        'SELECT tool,enabled FROM project_tool_permissions WHERE project_id=?', (project_id,))}
    return {tool: values.get(tool, default) for tool, default in BUILTIN_DEFAULTS.items()}


def require_tool(connection, project_id, tool):
    row = connection.execute("SELECT enabled FROM project_tool_permissions WHERE project_id=? AND tool=?", (project_id, tool)).fetchone()
    if tool not in BUILTIN_DEFAULTS or not (bool(row[0]) if row else BUILTIN_DEFAULTS[tool]):
        raise HTTPException(403, "Tool permission denied")


def budget_summary(connection, project_id):
    connection.execute("INSERT INTO project_budgets(project_id) VALUES(?) ON CONFLICT DO NOTHING", (project_id,))
    limits = dict(connection.execute("SELECT * FROM project_budgets WHERE project_id=?", (project_id,)).fetchone())
    usage = connection.execute("""SELECT count(*) requests,
                  COALESCE(sum(COALESCE(actual_output_tokens,max_output_tokens)),0) output_tokens,
                  COALESCE(sum(CASE WHEN state='reserved' THEN max_output_tokens ELSE 0 END),0) reserved_tokens,
                  COALESCE(sum(CASE WHEN state='unknown' THEN 1 ELSE 0 END),0) unknown_runs
                  FROM (
                    SELECT max_output_tokens,actual_output_tokens,state FROM usage_reservations WHERE project_id=? AND state<>'released'
                    UNION ALL
                    SELECT max_output_tokens,actual_output_tokens,state FROM chat_usage WHERE project_id=? AND state<>'released'
                  )""", (project_id, project_id)).fetchone()
    coding_runs=connection.execute('SELECT count(*) FROM coding_runs WHERE project_id=?',(project_id,)).fetchone()[0]
    return {**limits, **dict(usage), 'external_coding_runs':coding_runs,'external_coding_usage':'unknown_not_in_token_totals', "currency_cost": None, "currency_cost_status": "unknown_not_priced",
            "units": "requests and output tokens; unknown usage retains the reserved upper bound"}


def reserve(connection, run_token, project_id, task_id, settings):
    # Caller must hold the same write transaction as the run claim.
    require_tool(connection, project_id, "draft.generate")
    summary = budget_summary(connection, project_id)
    if summary['requests'] + 1 > summary['request_limit'] or summary['output_tokens'] + settings.max_tokens > summary['output_token_limit']:
        raise HTTPException(402, "Project budget exhausted; no model request sent")
    connection.execute("""INSERT INTO usage_reservations(id,project_id,task_id,max_output_tokens,state,model,provider)
                          VALUES(?,?,?,?,'reserved',?,?)""", (run_token, project_id, task_id, settings.max_tokens, settings.model, settings.provider))


def reserve_chat(connection, run_token, project_id, settings):
    # Caller must hold a write transaction (BEGIN IMMEDIATE).
    require_tool(connection, project_id, "draft.generate")
    summary = budget_summary(connection, project_id)
    if summary['requests'] + 1 > summary['request_limit'] or summary['output_tokens'] + settings.max_tokens > summary['output_token_limit']:
        raise HTTPException(402, "Project budget exhausted; no model request sent")
    connection.execute("""INSERT INTO chat_usage(id,project_id,max_output_tokens,state,model,provider)
                          VALUES(?,?,?,'reserved',?,?)""", (run_token, project_id, settings.max_tokens, settings.model, settings.provider))


def dispatch_reservation(connection, run_token):
    connection.execute("UPDATE usage_reservations SET dispatched_at=? WHERE id=? AND state='reserved'", (time.time(), run_token))


def dispatch_chat_reservation(connection, run_token):
    connection.execute("UPDATE chat_usage SET dispatched_at=? WHERE id=? AND state='reserved'", (time.time(), run_token))


def settle(connection, run_token, usage=None):
    usage = usage if isinstance(usage, dict) else {}
    output = usage.get('completion_tokens')
    prompt = usage.get('prompt_tokens')
    valid_output = isinstance(output, int) and not isinstance(output, bool) and output >= 0
    valid_prompt = isinstance(prompt, int) and not isinstance(prompt, bool) and prompt >= 0
    connection.execute("""UPDATE usage_reservations SET state=?,actual_input_tokens=?,actual_output_tokens=?
                      WHERE id=? AND state IN ('reserved','unknown')""",
                       ('settled' if valid_output else 'unknown', prompt if valid_prompt else None, output if valid_output else None, run_token))


def settle_chat(connection, run_token, usage=None, message_id=None):
    usage = usage if isinstance(usage, dict) else {}
    output = usage.get('completion_tokens')
    prompt = usage.get('prompt_tokens')
    valid_output = isinstance(output, int) and not isinstance(output, bool) and output >= 0
    valid_prompt = isinstance(prompt, int) and not isinstance(prompt, bool) and prompt >= 0
    connection.execute("""UPDATE chat_usage SET state=?,actual_input_tokens=?,actual_output_tokens=?,
                          message_id=COALESCE(?,message_id)
                          WHERE id=? AND state IN ('reserved','unknown')""",
                       ('settled' if valid_output else 'unknown', prompt if valid_prompt else None,
                        output if valid_output else None, message_id, run_token))


def retire(connection, run_token):
    connection.execute("""UPDATE usage_reservations SET state=CASE WHEN dispatched_at IS NULL THEN 'released' ELSE 'unknown' END
                       WHERE id=? AND state='reserved'""", (run_token,))


def save_artifact(connection, task_id, project_id, content, kind='draft'):
    version = connection.execute("SELECT COALESCE(max(version),0)+1 FROM artifact_versions WHERE task_id=?", (task_id,)).fetchone()[0]
    artifact_id = secrets.token_hex(16)
    digest = hashlib.sha256(content.encode()).hexdigest()
    connection.execute("INSERT INTO artifact_versions(id,project_id,task_id,version,kind,content,content_hash) VALUES(?,?,?,?,?,?,?)", (artifact_id, project_id, task_id, version, kind, content, digest))
    connection.execute("UPDATE approvals SET status='stale' WHERE task_id=? AND status='approved'", (task_id,))
    return artifact_id


def approve(connection, task_id, project_id, review):
    latest = connection.execute("SELECT * FROM artifact_versions WHERE task_id=? AND project_id=? ORDER BY version DESC LIMIT 1", (task_id, project_id)).fetchone()
    if not latest or not review.artifact_version_id:
        raise HTTPException(422, "Review must identify the exact artifact_version_id")
    if latest['id'] != review.artifact_version_id:
        raise HTTPException(409, "Artifact version is stale; review the current version")
    if review.action == 'revise':
        connection.execute("UPDATE approvals SET status='stale' WHERE task_id=? AND status='approved'", (task_id,))
        return None
    require_tool(connection, project_id, "draft.accept" if review.approval_action == 'draft.accept' else 'external.publish')
    if review.approval_action == 'draft.accept' and review.destination != 'workspace':
        raise HTTPException(422, "Draft acceptance destination must be workspace")
    approval_id = secrets.token_hex(16)
    connection.execute("""INSERT INTO approvals(id,project_id,task_id,artifact_version_id,content_hash,action,destination,expires_at,status)
                       VALUES(?,?,?,?,?,?,?,?,'approved')""", (approval_id, project_id, task_id, latest['id'], latest['content_hash'], review.approval_action, review.destination, time.time() + review.expires_in_seconds))
    return approval_id


def validate_approval(connection, approval_id, project_id, artifact_id, action, destination):
    row = connection.execute("""SELECT a.*,v.content,v.version FROM approvals a JOIN artifact_versions v
               ON v.id=a.artifact_version_id AND v.project_id=a.project_id AND v.task_id=a.task_id
               WHERE a.id=? AND a.project_id=?""", (approval_id, project_id)).fetchone()
    if not row:
        raise HTTPException(404, "Approval not found in project")
    latest = connection.execute("SELECT id FROM artifact_versions WHERE task_id=? AND project_id=? ORDER BY version DESC LIMIT 1", (row['task_id'], project_id)).fetchone()
    if (row['status'] != 'approved' or row['expires_at'] <= time.time() or row['artifact_version_id'] != artifact_id
            or row['action'] != action or row['destination'] != destination or not latest or latest[0] != artifact_id
            or hashlib.sha256(row['content'].encode()).hexdigest() != row['content_hash']):
        raise HTTPException(409, "Approval is stale, expired or bound to a different action/destination")
    require_tool(connection, project_id, 'external.publish' if action == 'publish' else 'draft.accept')
    return dict(row)
