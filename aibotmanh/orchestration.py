"""Bounded DAG execution within one existing durable queue job.

Only Content calls a provider, through TaskService's existing budget/dispatch gates.
Local adapters run outside write transactions; each completion is fenced and durable.
"""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import hashlib
import json
import time

from fastapi import HTTPException

from aibotmanh import workflow
from aibotmanh.agents import content
from aibotmanh.agents._inputs import ArtifactRef, json_text
from aibotmanh.queue import dependencies_ready, is_paused
from aibotmanh.sensitive import reject_context
from aibotmanh.storage import connect

PROJECT_CONCURRENCY = 4
MAX_STEP_ATTEMPTS = 3
SUCCESS = frozenset(('review', 'candidate', 'ready_for_owner_review', 'needs_evidence_review'))


def decode_draft(value):
    value = json.loads(value)
    if value.pop('format') != 'content_draft_v1':
        raise HTTPException(409, 'Checkpoint Content không hợp lệ.')
    parts = tuple(content.DraftPart(p['kind'], p['text'], content.Citation(**p['citation'])
                                   if p['citation'] else None) for p in value.pop('parts'))
    parent = value.pop('parent')
    return content.Draft(**value, parts=parts, parent=ArtifactRef(**parent) if parent else None)


class Orchestrator:
    def __init__(self, path, queue, job, task, plan):
        self.path, self.queue, self.job, self.task, self.plan = path, queue, job, task, plan
        self.nodes = {s['agent']: s for s in workflow.ordered_steps(plan[0], task['project_id'])}
        if task['agent'] not in self.nodes or ('content' in self.nodes and task['agent'] != 'content'):
            raise HTTPException(409, 'Vai trò tác vụ không khớp kế hoạch.')
        self.limit = plan[1].get('max_concurrency', 2)
        if type(self.limit) is not int or not 1 <= self.limit <= PROJECT_CONCURRENCY:
            raise HTTPException(409, 'Giới hạn song song không hợp lệ.')
        self.digest = hashlib.sha256(json_text(plan).encode()).hexdigest()
        self.needs_content = False

    def guard(self, db):
        current = db.execute('''SELECT j.id FROM jobs j JOIN tasks t ON t.id=j.task_id
            AND t.project_id=j.project_id WHERE j.id=? AND j.project_id=? AND j.task_id=?
            AND j.status='running' AND j.attempt_token=? AND j.lease_until>?
            AND t.status='running' AND t.run_token=? AND t.agent=? AND t.request=?''',
            (self.job['id'], self.task['project_id'], self.task['id'], self.job['attempt_token'],
             time.time(), self.job['attempt_token'], self.task['agent'], self.task['request'])).fetchone()
        if (not current or is_paused(db, self.task['project_id']) or
                not dependencies_ready(db, self.task['id'], self.task['project_id'])):
            raise HTTPException(409, 'Luồng đã dừng, bị hủy hoặc hết lease.')
        stored = workflow.get(db, self.task['project_id'], self.task['id'])
        if hashlib.sha256(json_text(stored).encode()).hexdigest() != self.digest:
            raise HTTPException(409, 'Kế hoạch thay đổi trong lúc chạy.')

    def rows(self, db):
        rows = {r['role']: dict(r) for r in db.execute(
            'SELECT * FROM agent_workflow_steps WHERE job_id=?', (self.job['id'],))}
        if any(r['project_id'] != self.task['project_id'] or r['task_id'] != self.task['id']
               or r['graph_hash'] != self.digest or role not in self.nodes for role, r in rows.items()):
            raise HTTPException(409, 'Checkpoint không thuộc kế hoạch hiện tại.')
        return rows

    def prepare(self):
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            self.guard(db)
            for role in self.nodes:
                db.execute('''INSERT INTO agent_workflow_steps(job_id,project_id,task_id,role,graph_hash,state)
                    VALUES(?,?,?,?,?,'pending') ON CONFLICT DO NOTHING''',
                    (self.job['id'], self.task['project_id'], self.task['id'], role, self.digest))
            rows = self.rows(db)
            for role, row in rows.items():
                if row['state'] == 'running' and row['attempt_token'] != self.job['attempt_token']:
                    # A dispatched Content without a durable response is blocked by queue recovery.
                    db.execute("UPDATE agent_workflow_steps SET state='pending',attempt_token=NULL WHERE job_id=? AND role=?",
                               (self.job['id'], role))

    def claim(self, db, role):
        self.guard(db)
        rows = self.rows(db)
        row = rows[role]
        if row['state'] != 'pending':
            return False
        if not all(rows[p]['state'] == 'succeeded' for p in self.nodes[role]['depends_on']):
            return False
        active = db.execute('''SELECT count(*) FROM agent_workflow_steps s JOIN jobs j ON j.id=s.job_id
            WHERE s.project_id=? AND s.state='running' AND j.status='running'
            AND s.attempt_token=j.attempt_token AND j.lease_until>?''',
            (self.task['project_id'], time.time())).fetchone()[0]
        own = sum(r['state'] == 'running' for r in rows.values())
        if active >= PROJECT_CONCURRENCY or own >= self.limit:
            return False
        if row['attempts'] >= MAX_STEP_ATTEMPTS:
            self.save(db, role, {'status': 'blocked', 'reason': 'step_iteration_limit'}, 'blocked')
            return False
        return db.execute('''UPDATE agent_workflow_steps SET state='running',attempt_token=?,attempts=attempts+1
            WHERE job_id=? AND role=? AND state='pending' ''',
            (self.job['attempt_token'], self.job['id'], role)).rowcount == 1

    def save(self, db, role, result, state, draft=None):
        self.guard(db)
        reject_context(result)
        db.execute('''UPDATE agent_workflow_steps SET state=?,result=?,draft=?,attempt_token=NULL
            WHERE job_id=? AND role=?''', (state, json_text(result), draft, self.job['id'], role))
        reports = {r['role']: json.loads(r['result']) for r in self.rows(db).values() if r['result']}
        workflow.checkpoint(db, self.job, reports)

    def execute(self, role, reports, draft):
        with connect(self.path, read_only=True) as db:
            self.guard(db)
            return workflow.run_local_steps(db, self.task, self.plan, steps=dict(reports),
                                            draft=draft, only_role=role)[role]

    def advance(self):
        self.prepare()
        running = {}
        # At most six nodes, three attempts each. Waiting for another job's slots is not a dispatch.
        with ThreadPoolExecutor(max_workers=self.limit) as pool:
            while True:
                launch = []
                with connect(self.path) as db:
                    db.execute('BEGIN IMMEDIATE')
                    self.guard(db)
                    rows = self.rows(db)
                    reports = {r: json.loads(v['result']) for r, v in rows.items() if v['result']}
                    draft = decode_draft(rows['content']['draft']) if rows.get('content', {}).get('draft') else None
                    waiting = False
                    for role, row in rows.items():
                        if row['state'] == 'running' and role not in running.values():
                            waiting = True
                        if row['state'] != 'pending':
                            continue
                        parents = [rows[p]['state'] for p in self.nodes[role]['depends_on']]
                        if any(p in ('blocked', 'failed', 'cancelled') for p in parents):
                            self.save(db, role, {'status': 'blocked', 'reason': 'dependency_not_succeeded'}, 'blocked')
                            waiting = True
                            continue
                        if not all(p == 'succeeded' for p in parents):
                            continue
                        if role == 'content':
                            self.needs_content = True
                            continue
                        waiting = True
                        if len(running) + len(launch) < self.limit and self.claim(db, role):
                            launch.append((role, reports, draft))
                # Commit every claim before adapters can run or the process can exit.
                for role, reports, draft in launch:
                    running[pool.submit(self.execute, role, reports, draft)] = role
                if not running:
                    if waiting:
                        time.sleep(.02)
                        continue
                    with connect(self.path) as db:
                        rows = self.rows(db)
                    return ({r: json.loads(v['result']) for r, v in rows.items() if v['result']}, draft)
                completed, _ = wait(running, timeout=.1, return_when=FIRST_COMPLETED)
                for future in completed:
                    role = running.pop(future)
                    try:
                        result = future.result()
                        state = 'succeeded' if result.get('status') in SUCCESS else 'blocked'
                    except Exception:
                        result, state = {'status': 'failed', 'reason': 'agent_step_failed'}, 'failed'
                    with connect(self.path) as db:
                        db.execute('BEGIN IMMEDIATE')
                        self.guard(db)
                        row = self.rows(db)[role]
                        if row['state'] != 'running' or row['attempt_token'] != self.job['attempt_token']:
                            raise HTTPException(409, 'Kết quả bước đã hết hiệu lực.')
                        self.save(db, role, result, state)

    def claim_content(self):
        while True:
            with connect(self.path) as db:
                db.execute('BEGIN IMMEDIATE')
                self.guard(db)
                if self.rows(db)['content']['state'] != 'pending':
                    raise HTTPException(409, 'Content đã được nhận hoặc không còn sẵn sàng.')
                if self.claim(db, 'content'):
                    return
            time.sleep(.02)

    def save_content(self, db, draft):
        self.guard(db)
        row = self.rows(db)['content']
        if row['state'] != 'running' or row['attempt_token'] != self.job['attempt_token']:
            raise HTTPException(409, 'Kết quả Content đã hết hiệu lực.')
        value = content.artifact_for_commit(db, workflow.worker_principal(self.task['project_id']), draft)
        self.save(db, 'content', {'status': 'review', 'draft_sha256': draft.content_hash}, 'succeeded', value)
        # The response and usage are now durable. Recovery may resume local QA without another API call.
        db.execute('UPDATE jobs SET external_started_at=NULL WHERE id=?', (self.job['id'],))

    def finish(self, reports, draft):
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            self.guard(db)
            return workflow.finalize(db, self.queue, self.job, self.task, reports, draft)
