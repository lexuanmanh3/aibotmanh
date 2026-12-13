"""O05 fixtures: real queue/SQLite/API, bounded races and process-loss boundaries."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from aibotmanh import workflow
from aibotmanh.orchestration import Orchestrator
from aibotmanh.queue import DurableQueue, Worker
from aibotmanh.storage import connect, initialize, SCHEMA_VERSION
from scripts.backup_database import backup
import test_system_integration as fixtures

SYSTEM_ROOT = os.environ.get('SystemRoot')


class ProcessLost(BaseException):
    pass


class OrchestrationTests(TestCase):
    for _name in ('setUp', 'plan', 'detail', 'credential', 'provider_selection', 'fixture_crawl'):
        locals()[_name] = getattr(fixtures.SystemIntegrationTests, _name)

    def states(self, task_id):
        return {r['role']: r['state'] for r in self.detail(task_id)['workflow']['steps']}

    def independent(self, *, limit=2):
        task_id = self.plan('Nghiên cứu logistics và SEO', max_concurrency=limit)['task_id']
        with connect(self.path) as db:
            plan = json.loads(db.execute('SELECT plan FROM agent_workflows WHERE task_id=?', (task_id,)).fetchone()[0])
            for step in plan['steps']:
                step['depends_on'] = []
            db.execute('UPDATE agent_workflows SET plan=? WHERE task_id=?', (json.dumps(plan), task_id))
        return task_id

    def recover(self):
        with connect(self.path) as db:
            db.execute("UPDATE jobs SET lease_until=0 WHERE status='running'")
        DurableQueue(self.path).claim('recovery-fixture', self.project)
        with connect(self.path) as db:
            db.execute("UPDATE jobs SET available_at=0 WHERE status='retry_wait'")

    def test_validation_rejects_corrupt_graph_before_any_dispatch(self):
        base = {'project_id': self.project, 'steps': [
            {'agent': 'research', 'depends_on': []}, {'agent': 'content', 'depends_on': ['research']},
            {'agent': 'qa', 'depends_on': ['content']}]}
        bad = []
        for mutate in (
            lambda p: p.update(project_id=self.other), lambda p: p.update(project_id=True),
            lambda p: p['steps'][0].update(agent='publish'),
            lambda p: p['steps'][0].update(depends_on=['content']),
            lambda p: p['steps'][1].update(depends_on=['missing']),
            lambda p: p['steps'][1].update(depends_on=['research', 'research']),
            lambda p: p['steps'][2].update(depends_on=[]),
            lambda p: p['steps'].append(p['steps'][0]),
        ):
            plan = deepcopy(base)
            mutate(plan)
            bad.append(plan)
        bad += [[], None, {'project_id': self.project, 'steps': []}]
        for plan in bad:
            with self.subTest(plan=plan), self.assertRaises(HTTPException):
                workflow.ordered_steps(plan, self.project)
        base['steps'].reverse()
        self.assertEqual([s['agent'] for s in workflow.ordered_steps(base, self.project)],
                         ['research', 'content', 'qa'])
        task = self.plan('Nghiên cứu logistics và viết nội dung')['task_id']
        with connect(self.path) as db:
            db.execute('UPDATE agent_workflows SET plan=? WHERE task_id=?', (json.dumps(bad[0]), task))
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'blocked')
            provider.assert_not_called()

    def test_independent_steps_overlap_and_worker_claim_is_unique(self):
        task = self.independent()
        barrier = threading.Barrier(2, timeout=5)
        calls = []
        def execute(_, role, reports, draft):
            calls.append(role)
            barrier.wait()
            return {'status': 'review'}
        with patch.object(Orchestrator, 'execute', execute), ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: Worker(self.path).run_once(self.project), range(2)))
        self.assertEqual(sorted(r['status'] for r in results), ['idle', 'review'])
        self.assertCountEqual(calls, ['research', 'seo'])
        self.assertEqual(set(self.states(task).values()), {'succeeded'})

    def test_project_cap_under_competing_workflows(self):
        tasks = [self.independent() for _ in range(3)]
        lock, release, full = threading.Lock(), threading.Event(), threading.Event()
        active = maximum = 0
        def execute(_, role, reports, draft):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
                if active == 4:
                    full.set()
            if not release.wait(6):
                raise AssertionError('Fixture did not reach four concurrent steps')
            with lock:
                active -= 1
            return {'status': 'review'}
        with patch.object(Orchestrator, 'execute', execute), ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(Worker(self.path).run_once, self.project) for _ in tasks]
            try:
                self.assertTrue(full.wait(5))
                self.assertEqual(maximum, 4)
                registry = self.client.get('/api/agent-registry' + self.query).json()
                self.assertTrue(any(r['id'] == 'seo' and r['state'] == 'running' for r in registry))
                self.assertFalse(any(r['id'] == 'content' and r['state'] == 'running' for r in registry))
            finally:
                release.set()
            self.assertTrue(all(f.result(timeout=10)['status'] == 'review' for f in futures))
        self.assertEqual(maximum, 4)

    def test_serial_limit_and_input_bounds(self):
        task = self.independent(limit=1)
        calls = []
        with patch.object(Orchestrator, 'execute', lambda _, role, *_args: calls.append(role) or {'status': 'review'}):
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
        self.assertEqual(calls, ['research', 'seo'])
        for value in (0, 5, True, '2'):
            response = self.client.post(self.route, headers={'Idempotency-Key': 'invalid-bound'},
                json={'request': 'SEO', 'project_id': self.project, 'max_concurrency': value})
            self.assertEqual(response.status_code, 422)
        reader = self.credential('reader')
        self.assertEqual(self.client.get(f'/api/tasks/{task}?project_id={self.other}', headers=reader).status_code, 404)

    def test_legacy_v16_key_remains_idempotent_after_upgrade(self):
        request, key = 'Viết bản nháp logistics', 'legacy-v16'
        task = self.plan(request, key=key)['task_id']
        legacy_options = {'qa_artifact_id': None, 'learning': None}
        digest = hashlib.sha256(workflow.json_text([request, legacy_options, True]).encode()).hexdigest()
        with connect(self.path) as db:
            db.execute('UPDATE agent_workflows SET request_hash=?,options=? WHERE task_id=?',
                       (digest, json.dumps(legacy_options), task))
        replay = self.plan(request, key=key, max_concurrency=2)
        self.assertTrue(replay['deduplicated'])
        self.assertEqual(replay['task_id'], task)
        response = self.client.post(self.route, headers={'Idempotency-Key': key},
            json={'request': request, 'project_id': self.project, 'max_concurrency': 3})
        self.assertEqual(response.status_code, 409)

    def test_content_waits_for_project_capacity_then_runs(self):
        self.provider_selection()
        tasks = [self.plan('Viết bản nháp logistics')['task_id'] for _ in range(5)]
        lock, full, release = threading.Lock(), threading.Event(), threading.Event()
        active = maximum = calls = 0
        def generate(_):
            nonlocal active, maximum, calls
            with lock:
                calls += 1
                active += 1
                maximum = max(maximum, active)
                if active == 4:
                    full.set()
            if not release.wait(6):
                raise AssertionError('Fixture did not fill content slots')
            with lock:
                active -= 1
            return '{"parts":[{"kind":"copy","text":"CAPACITY FIXTURE"}]}'
        with patch('aibotmanh.tasks.create_provider') as provider, ThreadPoolExecutor(max_workers=5) as pool:
            provider.return_value.generate.side_effect = generate
            futures = [pool.submit(Worker(self.path).run_once, self.project) for _ in tasks]
            try:
                self.assertTrue(full.wait(5))
                self.assertEqual(calls, 4)
                self.assertFalse(any(f.done() for f in futures))
            finally:
                release.set()
            self.assertTrue(all(f.result(timeout=15)['status'] == 'review' for f in futures))
        self.assertEqual((calls, maximum), (5, 4))

    def test_workflows_share_atomic_project_budget_under_race(self):
        self.provider_selection()
        for _ in range(2):
            self.plan('Viết bản nháp logistics')
        with connect(self.path) as db:
            db.execute('INSERT INTO project_budgets(project_id,request_limit) VALUES(?,1)', (self.project,))
        with patch('aibotmanh.tasks.create_provider') as provider, ThreadPoolExecutor(max_workers=2) as pool:
            provider.return_value.generate.return_value = '{"parts":[{"kind":"copy","text":"BUDGET FIXTURE"}]}'
            results = list(pool.map(lambda _: Worker(self.path).run_once(self.project), range(2)))
            self.assertEqual(provider.return_value.generate.call_count, 1)
        self.assertEqual(sorted(r['status'] for r in results), ['blocked', 'review'])
        self.assertIn('budget_exhausted', [r.get('reason') for r in results])

    def test_failed_ancestor_blocks_entire_chain_without_calling_model(self):
        task = self.plan('Nghiên cứu logistics SEO và viết nội dung')['task_id']
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'blocked')
            provider.assert_not_called()
        self.assertEqual(self.states(task), dict.fromkeys(('research', 'seo', 'content', 'qa'), 'blocked'))
        self.assertEqual(self.client.get(f'/api/tasks/{task}/artifacts' + self.query).json()[0]['kind'], 'agent_report')

    def test_exception_is_sanitized_and_does_not_run_descendants(self):
        task = self.plan('Nghiên cứu logistics SEO')['task_id']
        with patch.object(Orchestrator, 'execute', side_effect=ValueError('PRIVATE FIXTURE DIAGNOSTIC')):
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'blocked')
        detail = self.detail(task)
        self.assertEqual(self.states(task), {'research': 'failed', 'seo': 'blocked'})
        self.assertNotIn('PRIVATE FIXTURE DIAGNOSTIC', json.dumps(detail))

    def test_cancel_and_pause_discard_late_local_result(self):
        for action in ('cancel', 'pause'):
            with self.subTest(action=action):
                task = self.plan('Nghiên cứu logistics và viết nội dung')['task_id']
                def execute(_, role, reports, draft):
                    queue = DurableQueue(self.path)
                    queue.cancel(task, self.project) if action == 'cancel' else queue.pause(self.project, True)
                    return {'status': 'review'}
                with patch.object(Orchestrator, 'execute', execute), patch('aibotmanh.tasks.create_provider') as provider:
                    Worker(self.path).run_once(self.project)
                    provider.assert_not_called()
                self.assertEqual(self.detail(task)['status'], 'cancelled' if action == 'cancel' else 'blocked')
                self.assertEqual(self.client.get(f'/api/tasks/{task}/artifacts' + self.query).json(), [])
                self.assertNotIn('succeeded', self.states(task).values())
                DurableQueue(self.path).pause(self.project, False)

    def test_restart_reuses_saved_predecessor_and_resumes_local_step(self):
        task = self.plan('Nghiên cứu logistics và SEO')['task_id']
        code = '''
import os, sys
from pathlib import Path
from unittest.mock import patch
from aibotmanh.orchestration import Orchestrator
from aibotmanh.queue import Worker
def execute(self, role, reports, draft):
    if role == 'seo':
        os._exit(73)
    return {'status': 'review'}
with patch.object(Orchestrator, 'execute', execute):
    Worker(Path(sys.argv[1])).run_once(int(sys.argv[2]))
'''
        environment = os.environ.copy()  # The active test fixture has already cleared provider/host settings.
        if SYSTEM_ROOT:
            environment['SystemRoot'] = SYSTEM_ROOT
        result = subprocess.run([sys.executable, '-c', code, str(self.path), str(self.project)],
                                env=environment, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 73, result.stderr)
        self.assertEqual(self.states(task), {'research': 'succeeded', 'seo': 'running'})
        self.recover()
        calls = []
        with patch.object(Orchestrator, 'execute', lambda _, role, *_args: calls.append(role) or {'status': 'review'}):
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
        self.assertEqual(calls, ['seo'])

    def test_restart_after_content_checkpoint_resumes_qa_without_provider_replay(self):
        self.provider_selection()
        task = self.plan('Viết bản nháp logistics')['task_id']
        with patch('aibotmanh.tasks.create_provider') as provider:
            provider.return_value.generate.return_value = '{"parts":[{"kind":"copy","text":"CONTENT CHECKPOINT FIXTURE"}]}'
            with patch.object(Orchestrator, 'execute', side_effect=ProcessLost()), self.assertRaises(ProcessLost):
                Worker(self.path).run_once(self.project)
            self.assertEqual(provider.return_value.generate.call_count, 1)
        self.assertEqual(self.states(task), {'content': 'succeeded', 'qa': 'running'})
        self.recover()
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'review')
            provider.assert_not_called()
        self.assertEqual(self.states(task), {'content': 'succeeded', 'qa': 'succeeded'})
        self.assertIn('CONTENT CHECKPOINT FIXTURE', self.detail(task)['result'])

    def test_ambiguous_dispatched_content_never_replays_on_restart(self):
        self.provider_selection()
        task = self.plan('Viết bản nháp logistics')['task_id']
        with patch('aibotmanh.tasks.create_provider') as provider:
            provider.return_value.generate.side_effect = ProcessLost()
            with self.assertRaises(ProcessLost):
                Worker(self.path).run_once(self.project)
        self.recover()
        with patch('aibotmanh.tasks.create_provider') as provider:
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'idle')
            provider.assert_not_called()
        self.assertEqual(self.detail(task)['status'], 'blocked')
        response = self.client.post(f'/api/tasks/{task}/enqueue' + self.query, json={},
                                    headers={'Idempotency-Key': 'replay-denied'})
        self.assertEqual(response.status_code, 409)
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT state FROM usage_reservations').fetchone()[0], 'unknown')

    def test_step_attempt_limit_and_schema_upgrade_preserve_checkpoints(self):
        task = self.independent()
        queue = DurableQueue(self.path)
        job = queue.claim('fixture', self.project)
        with connect(self.path) as db:
            row = dict(db.execute('SELECT * FROM tasks WHERE id=?', (task,)).fetchone())
            plan = workflow.get(db, self.project, task)
        runner = Orchestrator(self.path, queue, job, row, plan)
        runner.prepare()
        with connect(self.path) as db:
            db.execute('UPDATE agent_workflow_steps SET attempts=3 WHERE job_id=?', (job['id'],))
            db.execute('PRAGMA user_version=16')
        initialize(self.path)
        initialize(self.path)
        with patch.object(Orchestrator, 'execute') as execute:
            reports, draft = runner.advance()
            runner.finish(reports, draft)
            execute.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(set(self.states(task).values()), {'blocked'})
        restored = self.path.parent / 'checkpoint-backup.db'
        backup(self.path, restored)
        initialize(restored)
        with connect(restored) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM agent_workflow_steps').fetchone()[0], 2)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
