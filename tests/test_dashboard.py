import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.queue import DurableQueue


class DashboardTests(unittest.TestCase):
    def test_overview_timeline_and_assets_read_real_scoped_state(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'APP_TOKEN': 'dashboard-test-only-'+'x'*32}):
            with TestClient(create_app(Path(directory)/'ui.db')) as client:
                client.headers['Authorization']='Bearer '+os.environ['APP_TOKEN']
                project=client.get('/api/projects').json()[0]['id']
                other=client.post('/api/projects',json={'name':'DASHBOARD OTHER FIXTURE'}).json()['id']
                self.assertEqual(client.get(f'/api/overview?project_id={other}').json()['tasks'],{})
                task=client.post('/api/tasks',json={'project_id':project,'request':'UI TEST FIXTURE'}).json()['id']
                client.post(f'/api/tasks/{task}/enqueue?project_id={project}',json={},headers={'Idempotency-Key':'ui-fixture'})
                snapshot=client.get(f'/api/overview?project_id={project}').json()
                self.assertEqual(snapshot['tasks'],{'queued':1})
                self.assertEqual(snapshot['jobs'],{'queued':1})
                self.assertEqual(snapshot['active_runs'],0)
                DurableQueue(client.app.state.db_path).claim('actual-ui-worker')
                self.assertEqual(client.get(f'/api/overview?project_id={project}').json()['active_runs'],1)
                self.assertEqual(client.get(f'/api/events?project_id={other}').json(),[])
                self.assertIn('worker_claimed',[e['event'] for e in client.get(f'/api/events?project_id={project}').json()])
                self.assertNotIn('run_token',client.get(f'/api/tasks/{task}?project_id={project}').json())
                self.assertEqual(client.get(f'/api/tasks/{task}?project_id={other}').status_code,404)
                key=client.post(f'/api/projects/{project}/credentials',json={'label':'dashboard fixture'}).json()['token']
                headers={'Authorization':'Bearer '+key}
                for resource in ['overview','events','agent-registry','settings']:
                    self.assertEqual(client.get(f'/api/{resource}?project_id={other}',headers=headers).status_code,404)
                for asset in ['/assets/app.js','/assets/styles.css']:
                    self.assertEqual(client.get(asset).status_code,200)
                self.assertEqual(client.get('/assets/../.env').status_code,404)
                self.assertIn("script-src 'self'",client.get('/').headers['Content-Security-Policy'])
                self.assertNotIn(os.environ['APP_TOKEN'],client.get(f'/api/settings?project_id={project}').text)
