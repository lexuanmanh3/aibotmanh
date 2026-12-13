"""Durable queue shared by the API and workers.

Network outcomes are ambiguous: never automatically replay a dispatched model call.
Retries are bounded and only automatic before external dispatch. Fencing protects late output.
"""

import hashlib
import json
from pathlib import Path
import secrets
import threading
import time

from fastapi import HTTPException
from aibotmanh.openclaw import retire_run

from aibotmanh.storage import connect, insertion_order
from aibotmanh.tasks import find_task, project_exists


def event(connection, task_id, code):
    connection.execute("INSERT INTO logs(task_id,event) VALUES(?,?)", (task_id, code))


def is_paused(connection, project_id):
    return bool(connection.execute("SELECT 1 FROM project_controls WHERE project_id=? AND paused=1", (project_id,)).fetchone())


def dependencies_ready(connection, task_id, project_id):
    from aibotmanh.policy import validate_approval
    parents = connection.execute('''SELECT t.id,t.project_id,t.status FROM task_dependencies d
        JOIN tasks t ON t.id=d.depends_on WHERE d.task_id=? AND d.project_id=?''', (task_id, project_id))
    for parent in parents:
        if parent['project_id'] != project_id or parent['status'] not in ('approved','succeeded'):
            return False
        if parent['status'] == 'succeeded':
            continue
        approvals = connection.execute("SELECT id,artifact_version_id FROM approvals WHERE task_id=? AND project_id=? AND status='approved' AND action='draft.accept' AND destination='workspace'", (parent['id'],project_id))
        valid = False
        for approval in approvals:
            try:
                validate_approval(connection,approval['id'],project_id,approval['artifact_version_id'],'draft.accept','workspace')
                valid = True
                break
            except HTTPException:
                continue
        if not valid:
            return False
    return True


class DurableQueue:
    def __init__(self, path: Path, lease_seconds: float = 180):
        if lease_seconds <= 0:
            raise ValueError("Lease must be positive")
        self.path, self.lease_seconds = path, lease_seconds

    def enqueue(self, task_id, project_id, key, max_attempts=3, acknowledge_ambiguous_cost=False):
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            return self.enqueue_in_transaction(connection, task_id, project_id, key, max_attempts,
                                               acknowledge_ambiguous_cost)

    def enqueue_in_transaction(self, connection, task_id, project_id, key, max_attempts=3,
                               acknowledge_ambiguous_cost=False):
        if not key or not 1 <= len(key) <= 128:
            raise HTTPException(422, "Idempotency-Key of 1-128 characters is required")
        payload_hash = hashlib.sha256(json.dumps([task_id, max_attempts, acknowledge_ambiguous_cost]).encode()).hexdigest()
        task = find_task(connection, task_id, project_id)
        existing = connection.execute("SELECT id,task_id,status,payload_hash FROM jobs WHERE project_id=? AND idempotency_key=?", (project_id, key)).fetchone()
        if existing:
            if existing["payload_hash"] != payload_hash:
                raise HTTPException(409, "Idempotency key reused with a different payload")
            return {"job_id": existing["id"], "task_id": task_id, "status": existing["status"], "deduplicated": True}
        if is_paused(connection, project_id):
            raise HTTPException(409, "Project is paused")
        if task["status"] not in ("pending", "revision", "failed", "blocked"):
            raise HTTPException(409, "Task cannot be enqueued in its current state")
        if task["status"] == "blocked" and not acknowledge_ambiguous_cost:
            previous_dispatch = connection.execute(
                f"SELECT external_started_at FROM jobs WHERE task_id=? ORDER BY {insertion_order(connection)} DESC LIMIT 1",
                (task_id,),
            ).fetchone()
            uncertain = connection.execute("""SELECT 1 FROM openclaw_runs WHERE project_id=? AND task_id=?
                                               AND status IN ('dispatched','unknown','cancel_requested')""",
                                           (project_id, task_id)).fetchone()
            if (previous_dispatch and previous_dispatch[0] is not None) or uncertain:
                raise HTTPException(409, "Review the blocked run and acknowledge possible prior usage before retry")
        job_id = secrets.token_hex(16)
        connection.execute("INSERT INTO jobs(id,project_id,task_id,status,idempotency_key,payload_hash,max_attempts,available_at) VALUES(?,?,?,'queued',?,?,?,?)",
                           (job_id, project_id, task_id, key, payload_hash, max_attempts, time.time()))
        connection.execute("UPDATE tasks SET status='queued',run_token=NULL WHERE id=?", (task_id,))
        event(connection, task_id, "queued")
        return {"job_id": job_id, "task_id": task_id, "status": "queued", "deduplicated": False}

    def dependencies(self, task_id, project_id, dependencies):
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            task = find_task(connection, task_id, project_id)
            if task["status"] != "pending":
                raise HTTPException(409, "Set dependencies before enqueueing")
            connection.execute("DELETE FROM task_dependencies WHERE task_id=?", (task_id,))
            for parent in sorted(set(dependencies)):
                find_task(connection, parent, project_id)
                cycle = parent == task_id or connection.execute("""WITH RECURSIVE ancestors(id) AS (
                   SELECT depends_on FROM task_dependencies WHERE task_id=? UNION
                   SELECT d.depends_on FROM task_dependencies d JOIN ancestors a ON d.task_id=a.id)
                   SELECT 1 FROM ancestors WHERE id=?""", (parent, task_id)).fetchone()
                if cycle:
                    raise HTTPException(409, "Dependency cycle rejected")
                connection.execute("INSERT INTO task_dependencies(project_id,task_id,depends_on) VALUES(?,?,?)", (project_id, task_id, parent))
            event(connection, task_id, "dependencies_updated")
        return {"task_id": task_id, "dependencies": sorted(set(dependencies))}

    def pause(self, project_id, paused):
        with connect(self.path) as connection:
            project_exists(connection, project_id)
            connection.execute("INSERT INTO project_controls(project_id,paused) VALUES(?,?) ON CONFLICT(project_id) DO UPDATE SET paused=excluded.paused", (project_id, int(paused)))
        return {"project_id": project_id, "paused": paused}

    def cancel(self, task_id, project_id):
        from aibotmanh.policy import retire
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            task = find_task(connection, task_id, project_id)
            if task["status"] == "cancelled":
                return {"status": "cancelled"}
            if task["status"] in ("approved", "succeeded", "executing"):
                raise HTTPException(409, "Cannot cancel a completed or externally executing task")
            retire(connection, task['run_token'])
            connection.execute("""UPDATE openclaw_runs SET status=CASE WHEN status='preparing' THEN 'cancelled'
                               ELSE 'cancel_requested' END WHERE project_id=? AND task_id=?
                               AND status IN ('preparing','dispatched','unknown')""", (project_id, task_id))
            connection.execute("UPDATE tasks SET status='cancelled',run_token=NULL WHERE id=?", (task_id,))
            connection.execute("UPDATE jobs SET status='cancelled',attempt_token=NULL,lease_until=NULL WHERE task_id=? AND status IN ('queued','retry_wait','running','blocked')", (task_id,))
            connection.execute("""UPDATE agent_workflow_steps SET state='cancelled',attempt_token=NULL
                WHERE task_id=? AND project_id=? AND state IN ('pending','running')""", (task_id, project_id))
            event(connection, task_id, "cancelled")
        return {"status": "cancelled"}

    def _recover(self, connection, now, project_id):
        from aibotmanh.policy import retire
        query = "SELECT * FROM jobs WHERE status='running' AND lease_until<=?"
        params = [now]
        if project_id is not None:
            query += " AND project_id=?"
            params.append(project_id)
        for job in connection.execute(query, params).fetchall():
            retire(connection, job['attempt_token'])
            retire_run(connection, job['attempt_token'])
            if job["external_started_at"] is not None:
                status, task_status, code = "blocked", "blocked", "lease_expired_after_dispatch_review_usage"
            elif job["attempts"] >= job["max_attempts"]:
                status, task_status, code = "failed", "failed", "retry_limit_exhausted"
            else:
                status, task_status, code = "retry_wait", "queued", "lease_expired_retry_scheduled"
            delay = min(60, 2 ** job["attempts"])
            connection.execute("UPDATE jobs SET status=?,attempt_token=NULL,lease_until=NULL,error_code=?,available_at=? WHERE id=?", (status, code, now + delay, job["id"]))
            connection.execute("UPDATE tasks SET status=?,run_token=NULL WHERE id=? AND run_token=?", (task_status, job["task_id"], job["attempt_token"]))
            if status != 'retry_wait':
                connection.execute("""UPDATE agent_workflow_steps SET state='blocked',attempt_token=NULL
                    WHERE job_id=? AND state IN ('pending','running')""", (job['id'],))
            event(connection, job["task_id"], code)

    def claim(self, worker_id, project_id=None):
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = time.time()
            self._recover(connection, now, project_id)
            blocked = connection.execute("""SELECT DISTINCT j.id,j.task_id FROM jobs j JOIN task_dependencies d ON d.task_id=j.task_id
                         JOIN tasks p ON p.id=d.depends_on WHERE j.status IN ('queued','retry_wait')
                         AND p.status IN ('cancelled','failed','blocked') AND (CAST(? AS BIGINT) IS NULL OR j.project_id=?)""",
                         (project_id, project_id)).fetchall()
            for child in blocked:
                connection.execute("UPDATE jobs SET status='blocked',error_code='dependency_not_ready' WHERE id=?", (child['id'],))
                connection.execute("UPDATE tasks SET status='blocked' WHERE id=? AND status='queued'", (child['task_id'],))
                event(connection, child['task_id'], 'dependency_not_ready')
            query = """SELECT j.* FROM jobs j JOIN tasks t ON t.id=j.task_id AND t.project_id=j.project_id
                       WHERE j.status IN ('queued','retry_wait') AND j.available_at<=? AND t.status='queued'
                       AND NOT EXISTS(SELECT 1 FROM project_controls c WHERE c.project_id=j.project_id AND c.paused=1)
                       AND NOT EXISTS(SELECT 1 FROM task_dependencies d JOIN tasks p ON p.id=d.depends_on
                                      WHERE d.task_id=j.task_id AND p.status NOT IN ('approved','succeeded'))"""
            params = [now]
            if project_id is not None:
                query += " AND j.project_id=?"
                params.append(project_id)
            job = next((row for row in connection.execute(query + " ORDER BY j.available_at,j.id", params)
                        if dependencies_ready(connection,row['task_id'],row['project_id'])), None)
            if not job:
                return None
            token = secrets.token_hex(24)
            connection.execute("UPDATE jobs SET status='running',attempts=attempts+1,attempt_token=?,worker_id=?,lease_until=?,error_code=NULL WHERE id=?",
                               (token, worker_id, now + self.lease_seconds, job["id"]))
            connection.execute("UPDATE tasks SET status='running',run_token=?,started_at=? WHERE id=?", (token, int(now), job["task_id"]))
            event(connection, job["task_id"], "worker_claimed")
            return dict(connection.execute("SELECT * FROM jobs WHERE id=?", (job["id"],)).fetchone())

    def heartbeat(self, job):
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = time.time()
            return connection.execute("""UPDATE jobs SET lease_until=? WHERE id=? AND status='running'
                        AND attempt_token=? AND lease_until>?""", (now + self.lease_seconds, job["id"], job["attempt_token"], now)).rowcount == 1

    def dispatch(self, connection, job):
        if is_paused(connection, job["project_id"]):
            raise HTTPException(409, "Project paused before model dispatch")
        if not dependencies_ready(connection, job['task_id'], job['project_id']):
            raise HTTPException(409, 'Dependency approval is missing, revoked or expired')
        if connection.execute("""UPDATE jobs SET external_started_at=? WHERE id=? AND status='running'
                       AND attempt_token=? AND lease_until>?""", (time.time(), job["id"], job["attempt_token"], time.time())).rowcount != 1:
            raise HTTPException(409, "Worker lease is stale")

    def complete(self, connection, job, blocked_reason=None):
        if connection.execute("""UPDATE jobs SET status=?,error_code=?,attempt_token=NULL,lease_until=NULL
                    WHERE id=? AND status='running' AND attempt_token=? AND lease_until>?""",
                              ("blocked" if blocked_reason else "succeeded", blocked_reason, job["id"],
                        job["attempt_token"], time.time())).rowcount != 1:
            raise HTTPException(409, "Worker lease expired; late result discarded")

    def fail(self, job, error_code):
        from aibotmanh.policy import retire
        with connect(self.path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT * FROM jobs WHERE id=? AND status='running' AND attempt_token=?", (job["id"], job["attempt_token"])).fetchone()
            if not current:
                return
            retire(connection, job['attempt_token'])
            retire_run(connection, job['attempt_token'])
            connection.execute("UPDATE jobs SET status='blocked',attempt_token=NULL,lease_until=NULL,error_code=? WHERE id=?", (error_code, job["id"]))
            connection.execute("UPDATE tasks SET status='blocked',run_token=NULL WHERE id=? AND status IN ('running','failed')", (job["task_id"],))
            connection.execute("""UPDATE agent_workflow_steps SET state='blocked',attempt_token=NULL
                WHERE job_id=? AND state IN ('pending','running')""", (job['id'],))
            event(connection, job["task_id"], error_code)


class Worker:
    def __init__(self, path, lease_seconds=None):
        from aibotmanh.config import RuntimeSettings
        lease_seconds = RuntimeSettings.from_env().worker_lease_seconds if lease_seconds is None else lease_seconds
        self.queue = DurableQueue(path, lease_seconds)
        self.path = path
        self.worker_id = secrets.token_hex(8)

    def run_once(self, project_id=None):
        from aibotmanh.tasks import TaskService
        job = self.queue.claim(self.worker_id, project_id)
        if not job:
            return {"status": "idle"}
        stop = threading.Event()
        def heartbeat():
            while not stop.wait(self.queue.lease_seconds / 3):
                if not self.queue.heartbeat(job):
                    break
        thread = threading.Thread(target=heartbeat, daemon=True)
        thread.start()
        try:
            result = TaskService(self.path).run(job["task_id"], job["project_id"], job=job, queue=self.queue)
            return {"status": result["status"], "job_id": job["id"], "task_id": job["task_id"]}
        except HTTPException as error:
            code = "capability_unavailable" if error.status_code == 503 and error.detail == 'Agent capability is not implemented/configured' else "provider_configuration_missing" if error.status_code == 503 else "run_failed_review_usage" if error.status_code == 502 else "budget_exhausted" if error.status_code == 402 else "tool_permission_denied" if error.status_code == 403 else "run_interrupted"
            self.queue.fail(job, code)
            with connect(self.path) as connection:
                status = connection.execute("SELECT status FROM jobs WHERE id=?", (job["id"],)).fetchone()[0]
            return {"status": status, "job_id": job["id"], "reason": code}
        except Exception:
            self.queue.fail(job, "worker_error")
            return {"status": "blocked", "job_id": job["id"], "reason": "worker_error"}
        finally:
            stop.set()
            thread.join(timeout=5)
