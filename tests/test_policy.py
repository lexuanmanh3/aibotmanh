import concurrent.futures
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.policy import validate_approval
from aibotmanh.providers import ProviderError
from aibotmanh.queue import Worker
from aibotmanh.storage import connect


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'policy.db'
        env = {k: v for k, v in os.environ.items() if not k.startswith(('LLM_', 'OPENAI_'))}
        env.update(APP_TOKEN='policy-test-only-' + 'x'*32, LLM_PROVIDER='openai-compatible', LLM_BASE_URL='http://127.0.0.1:9999/v1', LLM_MODEL='fixture-model', LLM_MAX_TOKENS='2000')
        self.env = patch.dict(os.environ, env, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers['Authorization'] = 'Bearer ' + os.environ['APP_TOKEN']
        self.project = self.client.get('/api/projects').json()[0]['id']

    def task(self):
        return self.client.post('/api/tasks', json={'project_id': self.project, 'request': 'POLICY TEST FIXTURE'}).json()['id']

    def url(self, task, action):
        return f'/api/tasks/{task}/{action}?project_id={self.project}'

    def draft(self, task=None, text='TEST FIXTURE ONLY', usage=None):
        task = task or self.task()
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.return_value = text
            factory.return_value.last_usage = usage
            response = self.client.post(self.url(task, 'run'))
        self.assertEqual(response.status_code, 200, response.text)
        return task, response.json()['artifact_version_id']

    def budget(self, requests, tokens):
        return self.client.put(f'/api/projects/{self.project}/budget', json={'request_limit': requests, 'output_token_limit': tokens})

    def test_atomic_reservation_prevents_concurrent_budget_overspend(self):
        self.budget(1, 2000)
        first, second = self.task(), self.task()
        entered, release = threading.Event(), threading.Event()
        def generate(messages):
            entered.set()
            release.wait(5)
            return 'TEST FIXTURE ONLY'
        with patch('aibotmanh.tasks.create_provider') as factory, concurrent.futures.ThreadPoolExecutor(2) as pool:
            factory.return_value.generate.side_effect = generate
            call = pool.submit(self.client.post, self.url(first, 'run'))
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.client.post(self.url(second, 'run')).status_code, 402)
                snapshot = self.client.get(f'/api/budget?project_id={self.project}').json()
                self.assertEqual(snapshot['requests'], 1)
                self.assertEqual(snapshot['reserved_tokens'], 2000)
            finally:
                release.set()
            self.assertEqual(call.result(timeout=5).status_code, 200)
            self.assertEqual(factory.return_value.generate.call_count, 1)

    def test_usage_unknown_retains_bound_and_never_claims_zero_cost(self):
        self.budget(1, 2000)
        task = self.task()
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.side_effect = ProviderError('private body')
            self.assertEqual(self.client.post(self.url(task, 'run')).status_code, 502)
            self.assertEqual(self.client.post(self.url(task, 'run')).status_code, 402)
            self.assertEqual(factory.return_value.generate.call_count, 1)
        budget = self.client.get(f'/api/budget?project_id={self.project}').json()
        self.assertEqual((budget['unknown_runs'], budget['output_tokens']), (1, 2000))
        self.assertIsNone(budget['currency_cost'])
        usage = self.client.get(f'/api/usage?project_id={self.project}').json()[0]
        self.assertIsNone(usage['actual_output_tokens'])
        self.assertEqual(usage['state'], 'unknown')

    def test_actual_provider_usage_reconciles_upper_bound(self):
        self.budget(2, 2015)
        self.draft(usage={'prompt_tokens': 40, 'completion_tokens': 15})
        snapshot = self.client.get(f'/api/budget?project_id={self.project}').json()
        self.assertEqual(snapshot['output_tokens'], 15)
        self.assertEqual(snapshot['unknown_runs'], 0)
        self.draft(usage={'prompt_tokens': 40, 'completion_tokens': 15})
        snapshot = self.client.get(f'/api/budget?project_id={self.project}').json()
        self.assertEqual((snapshot['requests'], snapshot['output_tokens']), (2, 30))

    def test_tool_and_budget_denials_cannot_be_bypassed_by_worker(self):
        task = self.task()
        self.client.put(f'/api/projects/{self.project}/permissions', json={'tool': 'draft.generate', 'enabled': False})
        with patch('aibotmanh.tasks.create_provider') as factory:
            self.assertEqual(self.client.post(self.url(task, 'run')).status_code, 403)
            self.client.post(self.url(task, 'enqueue'), json={}, headers={'Idempotency-Key': 'denied-tool-test'})
            self.assertEqual(Worker(self.path).run_once()['reason'], 'tool_permission_denied')
            factory.return_value.generate.assert_not_called()
        self.assertEqual(self.client.get(f'/api/budget?project_id={self.project}').json()['requests'], 0)
        self.client.put(f'/api/projects/{self.project}/permissions', json={'tool': 'draft.generate', 'enabled': True})
        self.budget(0, 0)
        self.client.post(self.url(task, 'enqueue'), json={}, headers={'Idempotency-Key': 'denied-budget-test'})
        self.assertEqual(Worker(self.path).run_once()['reason'], 'budget_exhausted')

    def test_revised_artifact_is_immutable_and_old_version_cannot_be_approved(self):
        task, first = self.draft(text='TEST FIXTURE ONLY: first')
        self.assertEqual(self.client.post(self.url(task, 'review'), json={'action': 'approve'}).status_code, 422)
        self.assertEqual(self.client.post(self.url(task, 'review'), json={'action': 'revise', 'feedback': 'different angle', 'artifact_version_id': first}).status_code, 200)
        _, second = self.draft(task, 'TEST FIXTURE ONLY: second')
        self.assertNotEqual(first, second)
        self.assertEqual(self.client.post(self.url(task, 'review'), json={'action': 'approve', 'artifact_version_id': first}).status_code, 409)
        response = self.client.post(self.url(task, 'review'), json={'action': 'approve', 'artifact_version_id': second})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post(self.url(task, 'review'), json={'action': 'approve', 'artifact_version_id': second}).status_code, 409)
        artifacts = self.client.get(self.url(task, 'artifacts')).json()
        self.assertEqual([a['content'] for a in artifacts], ['TEST FIXTURE ONLY: second', 'TEST FIXTURE ONLY: first'])
        self.assertEqual(len(self.client.get(f'/api/approvals?project_id={self.project}').json()), 1)

    def test_approval_binding_action_destination_expiry_revoke_and_scope(self):
        task, artifact = self.draft()
        response = self.client.post(self.url(task, 'review'), json={'action': 'approve', 'artifact_version_id': artifact})
        approval = response.json()['approval_id']
        with connect(self.path) as connection:
            self.assertEqual(validate_approval(connection, approval, self.project, artifact, 'draft.accept', 'workspace')['task_id'], task)
            for version, action, destination in [(artifact, 'publish', 'workspace'), (artifact, 'draft.accept', 'other'), ('old', 'draft.accept', 'workspace')]:
                with self.assertRaises(HTTPException) as raised:
                    validate_approval(connection, approval, self.project, version, action, destination)
                self.assertEqual(raised.exception.status_code, 409)
            with self.assertRaises(HTTPException) as raised:
                validate_approval(connection, approval, self.project+99, artifact, 'draft.accept', 'workspace')
            self.assertEqual(raised.exception.status_code, 404)
            connection.execute('UPDATE approvals SET expires_at=? WHERE id=?', (time.time()-1, approval))
            with self.assertRaises(HTTPException):
                validate_approval(connection, approval, self.project, artifact, 'draft.accept', 'workspace')
        self.assertEqual(self.client.delete(f'/api/approvals/{approval}?project_id={self.project}').status_code, 200)
        with connect(self.path) as connection, self.assertRaises(HTTPException):
            validate_approval(connection, approval, self.project, artifact, 'draft.accept', 'workspace')

    def test_owner_control_and_private_scope_cover_new_policy_resources(self):
        other = self.client.post('/api/projects', json={'name': 'POLICY OTHER TEST'}).json()['id']
        credential = self.client.post(f'/api/projects/{self.project}/credentials', json={'label': 'policy test', 'role': 'editor'})
        self.assertEqual(credential.headers['Cache-Control'], 'no-store')
        headers = {'Authorization': 'Bearer ' + credential.json()['token']}
        for resource in ('budget', 'usage', 'permissions', 'approvals', 'jobs'):
            self.assertEqual(self.client.get(f'/api/{resource}?project_id={other}', headers=headers).status_code, 404)
        self.assertEqual(self.client.put(f'/api/projects/{self.project}/budget', json={'request_limit': 999, 'output_token_limit': 99999}, headers=headers).status_code, 403)
        self.assertEqual(self.client.put(f'/api/projects/{self.project}/permissions', json={'tool': 'external.publish', 'enabled': True}, headers=headers).status_code, 403)

    def test_all_private_routes_reject_missing_authentication(self):
        for route in self.client.app.routes:
            if not getattr(route, 'path', '').startswith('/api/'):
                continue
            path = re.sub(r'\{[^}]+\}', '1', route.path) + '?project_id=1'
            for method in route.methods:
                if method not in ('HEAD', 'OPTIONS'):
                    with self.subTest(path=path, method=method):
                        self.assertEqual(self.client.request(method, path, json={}, headers={'Authorization': ''}).status_code, 401)
