import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.queue import DurableQueue
from aibotmanh.storage import connect


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'manager.db'
        self.env = patch.dict(os.environ, {'APP_TOKEN': 'manager-test-only-'+'x'*32, 'LLM_PROVIDER': 'openai-compatible', 'LLM_BASE_URL': 'http://127.0.0.1:9999/v1', 'LLM_MODEL': 'fixture-model'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.client.headers['Authorization'] = 'Bearer '+os.environ['APP_TOKEN']
        self.project = self.client.get('/api/projects').json()[0]['id']

    def test_ambiguous_project_creates_no_task_and_name_or_context_resolves(self):
        other = self.client.post('/api/projects', json={'name': 'SNAPSAVE TEST'}).json()['id']
        response = self.client.post('/api/manager/tasks', json={'request': 'Viết nội dung'}).json()
        self.assertEqual(response['status'], 'needs_clarification')
        with connect(self.path) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM tasks').fetchone()[0], 0)
        chosen = self.client.post('/api/manager/tasks', json={'request': 'SEO cho SNAPSAVE TEST'}).json()
        self.assertEqual((chosen['project_id'], chosen['agent']), (other, 'seo'))
        explicit = self.client.post('/api/manager/tasks', json={'request': 'Nội dung', 'project_id': self.project}).json()
        self.assertEqual(explicit['project_id'], self.project)

    def test_project_resolution_never_lists_or_selects_unauthorized_projects(self):
        other = self.client.post('/api/projects', json={'name': 'PRIVATE OTHER TEST'}).json()['id']
        key = self.client.post(f'/api/projects/{self.project}/credentials', json={'label': 'manager fixture', 'role': 'editor'}).json()['token']
        headers = {'Authorization': 'Bearer '+key}
        response = self.client.post('/api/manager/tasks', json={'request': 'Viết nội dung'}, headers=headers).json()
        self.assertEqual(response['project_id'], self.project)
        self.assertNotIn('PRIVATE OTHER TEST', str(response))
        self.assertEqual(self.client.post('/api/manager/tasks', json={'request': 'Viết', 'project_id': other}, headers=headers).status_code, 404)

    def test_registry_uses_actual_lease_state_and_context_excludes_secrets(self):
        response = self.client.post('/api/manager/tasks', json={'request': 'Content test fixture'}).json()
        task = response['task_id']
        registry = self.client.get(f'/api/agent-registry?project_id={self.project}').json()
        self.assertTrue(all(agent['state']==('external' if agent['id']=='developer' else 'idle') for agent in registry))
        developer = next(agent for agent in registry if agent['id']=='developer')
        self.assertEqual(developer['execution_mode'], 'github_workflow')
        self.assertEqual(developer['active_runs'], [])
        queue = DurableQueue(self.path)
        queue.enqueue(task, self.project, 'manager-registry-test')
        job = queue.claim('actual-test-worker')
        registry = self.client.get(f'/api/agent-registry?project_id={self.project}').json()
        content = next(agent for agent in registry if agent['id']=='content')
        self.assertEqual(content['state'], 'running')
        self.assertEqual(content['active_runs'][0]['task_id'], task)
        self.assertNotIn('attempt_token', str(registry))
        queue.cancel(task, self.project)
        self.assertTrue(all(agent['state']==('external' if agent['id']=='developer' else 'idle') for agent in self.client.get(f'/api/agent-registry?project_id={self.project}').json()))

    def test_context_retrieves_relevant_older_memory_with_bounded_project_scope(self):
        with connect(self.path) as connection:
            connection.execute('INSERT INTO memory(project_id,content) VALUES(?,?)', (self.project, 'quy tắc cà phê đất đỏ TEST FIXTURE'))
            for n in range(25):
                connection.execute('INSERT INTO memory(project_id,content) VALUES(?,?)', (self.project, 'unrelated fixture '+str(n)))
        task = self.client.post('/api/tasks', json={'project_id': self.project, 'request': 'cà phê đất đỏ', 'agent': 'content'}).json()['id']
        with patch('aibotmanh.tasks.create_provider') as factory:
            factory.return_value.generate.return_value = 'TEST FIXTURE ONLY: contextual draft'
            response = self.client.post(f'/api/tasks/{task}/run?project_id={self.project}')
            self.assertEqual(response.status_code, 200, response.text)
            context = json.loads(factory.return_value.generate.call_args.args[0][1]['content'])
            self.assertIn('cà phê đất đỏ', context['memory'][0]['content'])
            self.assertLessEqual(context['context_limits']['memory_bytes'], 16000)
            self.assertNotIn(os.environ['APP_TOKEN'], str(context))
            self.assertEqual(context['memory'][0]['provenance'], 'manual_or_legacy_unverified')

    def test_unimplemented_design_does_not_masquerade_as_image_success(self):
        task = self.client.post('/api/tasks', json={'project_id': self.project, 'request': 'hình ảnh', 'agent': 'design'}).json()['id']
        with patch('aibotmanh.tasks.create_provider') as factory:
            self.assertEqual(self.client.post(f'/api/tasks/{task}/run?project_id={self.project}').status_code, 503)
            factory.assert_not_called()
