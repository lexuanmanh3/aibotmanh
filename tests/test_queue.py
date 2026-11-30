import concurrent.futures
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.providers import ProviderError
from aibotmanh.queue import DurableQueue, Worker
from aibotmanh.storage import connect


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "queue.db"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_"))}
        env.update(APP_TOKEN="queue-owner-test-only-" + "a" * 32, LLM_PROVIDER="openai-compatible", LLM_BASE_URL="http://127.0.0.1:9999/v1", LLM_MODEL="test-fixture")
        self.env = patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers["Authorization"] = "Bearer " + os.environ["APP_TOKEN"]
        self.project = self.client.get('/api/projects').json()[0]['id']
        self.queue = DurableQueue(self.path)

    def task(self):
        return self.client.post('/api/tasks', json={'project_id': self.project, 'request': 'QUEUE TEST FIXTURE'}).json()['id']

    def url(self, task, action):
        return f'/api/tasks/{task}/{action}?project_id={self.project}'

    def enqueue(self, task, key='test-event', **body):
        response = self.client.post(self.url(task, 'enqueue'), json=body, headers={'Idempotency-Key': key})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def state(self, task):
        with connect(self.path) as connection:
            return dict(connection.execute('SELECT * FROM tasks WHERE id=?', (task,)).fetchone())

    def test_duplicate_delivery_creates_exactly_one_job_and_event(self):
        task = self.task()
        first = self.enqueue(task)
        second = self.enqueue(task)
        self.assertEqual(first['job_id'], second['job_id'])
        self.assertTrue(second['deduplicated'])
        self.assertEqual(self.client.post(self.url(task, 'enqueue'), json={'max_attempts': 1}, headers={'Idempotency-Key': 'test-event'}).status_code, 409)
        with connect(self.path) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT count(*) FROM logs WHERE event='queued'").fetchone()[0], 1)

    def test_concurrent_claim_has_one_winner_and_does_not_expose_fence_token(self):
        task = self.task()
        self.enqueue(task)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            claims = list(pool.map(lambda n: DurableQueue(self.path).claim(str(n)), [1, 2]))
        self.assertEqual(sum(value is not None for value in claims), 1)
        listing = self.client.get(f'/api/jobs?project_id={self.project}')
        self.assertNotIn('attempt_token', listing.text)
        self.assertNotIn('idempotency_key', listing.text)

    def test_worker_process_restart_recovers_only_before_dispatch_with_retry_cap(self):
        task = self.task()
        self.enqueue(task, max_attempts=2)
        code = "from pathlib import Path; import sys; from aibotmanh.queue import DurableQueue; assert DurableQueue(Path(sys.argv[1])).claim('crashed-process')"
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        with connect(self.path) as connection:
            connection.execute('UPDATE jobs SET lease_until=?', (time.time()-1,))
        self.assertIsNone(DurableQueue(self.path).claim('restart-recovery'))
        with connect(self.path) as connection:
            self.assertEqual(connection.execute('SELECT status FROM jobs').fetchone()[0], 'retry_wait')
            connection.execute('UPDATE jobs SET available_at=?', (time.time()-1,))
        second = DurableQueue(self.path).claim('restart-worker')
        self.assertEqual(second['attempts'], 2)
        with connect(self.path) as connection:
            connection.execute('UPDATE jobs SET lease_until=?', (time.time()-1,))
        self.assertIsNone(DurableQueue(self.path).claim('final-recovery'))
        self.assertEqual(self.state(task)['status'], 'failed')
        self.assertFalse(self.queue.heartbeat(second))

    def test_dispatched_crash_blocks_instead_of_replaying_paid_call(self):
        task = self.task()
        self.enqueue(task)
        job = self.queue.claim('crash-after-dispatch')
        with connect(self.path) as connection:
            self.queue.dispatch(connection, job)
            connection.execute('UPDATE jobs SET lease_until=?', (time.time()-1,))
        self.assertIsNone(self.queue.claim('recovery'))
        self.assertEqual(self.state(task)['status'], 'blocked')
        self.assertEqual(self.client.post(self.url(task, 'enqueue'), json={}, headers={'Idempotency-Key': 'new-attempt'}).status_code, 409)
        self.enqueue(task, key='new-attempt', acknowledge_ambiguous_cost=True)

    def test_real_persisted_draft_worker_with_mock_model_and_restart(self):
        task = self.task()
        self.enqueue(task)
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.return_value = 'TEST FIXTURE ONLY — queue draft'
            result = Worker(self.path).run_once(self.project)
            self.assertEqual(result['status'], 'review')
            self.assertEqual(factory.return_value.generate.call_count, 1)
            self.assertEqual(Worker(self.path).run_once(self.project)['status'], 'idle')
        with TestClient(create_app(self.path)) as restarted:
            response = restarted.get(f'/api/tasks?project_id={self.project}', headers=dict(self.client.headers))
            self.assertEqual(response.json()[0]['result'], 'TEST FIXTURE ONLY — queue draft')
        self.assertEqual(self.client.get(f'/api/jobs?project_id={self.project}').json()[0]['status'], 'succeeded')

    def test_cancel_fences_late_output_and_is_idempotent(self):
        task = self.task()
        self.enqueue(task)
        def late_output(messages):
            self.assertEqual(self.client.post(self.url(task, 'cancel')).json()['status'], 'cancelled')
            return 'TEST FIXTURE ONLY: late result'
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.side_effect = late_output
            self.assertEqual(Worker(self.path).run_once()['status'], 'cancelled')
        self.assertEqual(self.state(task)['status'], 'cancelled')
        self.assertIsNone(self.state(task)['result'])
        self.assertEqual(self.client.post(self.url(task, 'cancel')).status_code, 200)

    def test_pause_persists_across_worker_restart_and_blocks_sync_bypass(self):
        task = self.task()
        self.enqueue(task)
        self.assertEqual(self.client.put(f'/api/projects/{self.project}/pause', json={'paused': True}).status_code, 200)
        self.assertEqual(Worker(self.path).run_once()['status'], 'idle')
        self.assertEqual(self.client.post(self.url(self.task(), 'run')).status_code, 409)
        self.client.put(f'/api/projects/{self.project}/pause', json={'paused': False})
        self.assertIsNotNone(DurableQueue(self.path).claim('unpaused'))

    def test_missing_config_and_provider_error_are_blocked_not_success_or_auto_retry(self):
        task = self.task()
        self.enqueue(task)
        with patch.dict(os.environ, {'LLM_MODEL': ''}):
            self.assertEqual(Worker(self.path).run_once()['status'], 'blocked')
        self.assertEqual(self.state(task)['status'], 'blocked')
        self.enqueue(task, key='configured-retry')  # No dispatch, no ambiguous cost acknowledgment needed.
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.side_effect = ProviderError('private model body')
            self.assertEqual(Worker(self.path).run_once()['status'], 'blocked')
            self.assertEqual(Worker(self.path).run_once()['status'], 'idle')
            self.assertEqual(factory.return_value.generate.call_count, 1)
        listing = self.client.get(f'/api/jobs?project_id={self.project}')
        self.assertNotIn('private model body', listing.text)

    def test_dependency_scope_cycles_and_approval_gate(self):
        parent, child = self.task(), self.task()
        self.assertEqual(self.client.put(self.url(child, 'dependencies'), json={'task_ids': [parent]}).status_code, 200)
        with patch('aibotmanh.tasks.create_provider') as factory:
            self.assertEqual(self.client.post(self.url(child,'run')).status_code,409)
            factory.return_value.generate.assert_not_called()
        self.assertEqual(self.client.put(self.url(parent, 'dependencies'), json={'task_ids': [child]}).status_code, 409)
        other = self.client.post('/api/projects', json={'name': 'OTHER QUEUE FIXTURE'}).json()['id']
        other_task = self.client.post('/api/tasks', json={'project_id': other, 'request': 'other fixture'}).json()['id']
        self.assertEqual(self.client.put(self.url(parent, 'dependencies'), json={'task_ids': [other_task]}).status_code, 404)
        self.enqueue(child)
        self.assertIsNone(self.queue.claim('waiting'))
        with connect(self.path) as connection:
            connection.execute("UPDATE tasks SET status='approved' WHERE id=?", (parent,))
        self.assertIsNone(self.queue.claim('legacy-status-is-not-approval'))
        with connect(self.path) as connection:
            connection.execute("UPDATE tasks SET status='pending' WHERE id=?", (parent,))
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.return_value='APPROVAL TEST FIXTURE ONLY'
            artifact=self.client.post(self.url(parent,'run')).json()['artifact_version_id']
        self.client.post(self.url(parent,'review'),json={'action':'approve','artifact_version_id':artifact})
        self.assertEqual(self.queue.claim('ready')['task_id'], child)

    def test_dependency_approval_revocation_expiry_and_dispatch_recheck(self):
        from fastapi import HTTPException
        for mode in ('revoked','expired','revoked_after_claim'):
            with self.subTest(mode=mode):
                parent,child=self.task(),self.task()
                self.client.put(self.url(child,'dependencies'),json={'task_ids':[parent]})
                with patch('aibotmanh.tasks.create_provider') as factory:
                    factory.return_value.generate.return_value='DEPENDENCY TEST FIXTURE ONLY'
                    artifact=self.client.post(self.url(parent,'run')).json()['artifact_version_id']
                approval=self.client.post(self.url(parent,'review'),json={'action':'approve','artifact_version_id':artifact}).json()['approval_id']
                self.enqueue(child,key='dependency-'+mode)
                job=self.queue.claim('before-revoke') if mode=='revoked_after_claim' else None
                if mode=='expired':
                    with connect(self.path) as connection:
                        connection.execute('UPDATE approvals SET expires_at=? WHERE id=?',(time.time()-1,approval))
                else:
                    self.assertEqual(self.client.delete(f'/api/approvals/{approval}?project_id={self.project}').status_code,200)
                synchronous=self.task()
                self.client.put(self.url(synchronous,'dependencies'),json={'task_ids':[parent]})
                with patch('aibotmanh.tasks.create_provider') as factory:
                    self.assertEqual(self.client.post(self.url(synchronous,'run')).status_code,409)
                    factory.return_value.generate.assert_not_called()
                with connect(self.path) as connection:
                    self.assertEqual(connection.execute('SELECT count(*) FROM usage_reservations WHERE task_id=?',(synchronous,)).fetchone()[0],0)
                if job:
                    with connect(self.path) as connection:
                        with self.assertRaises(HTTPException):
                            self.queue.dispatch(connection,job)
                else:
                    self.assertIsNone(self.queue.claim('after-revoke'))

    def test_project_token_cannot_control_worker_or_other_project(self):
        credential = self.client.post(f'/api/projects/{self.project}/credentials', json={'label': 'queue fixture', 'role': 'reader'}).json()['token']
        headers = {'Authorization': 'Bearer ' + credential}
        task = self.task()
        self.assertEqual(self.client.post(self.url(task, 'enqueue'), json={}, headers={**headers, 'Idempotency-Key': 'forbidden'}).status_code, 403)
        self.assertEqual(self.client.post(self.url(task, 'cancel'), headers=headers).status_code, 403)
        self.assertEqual(self.client.post(f'/api/worker/run-once?project_id={self.project}', headers=headers).status_code, 403)
        self.assertEqual(self.client.put(f'/api/projects/{self.project}/pause', json={'paused': True}, headers=headers).status_code, 403)
