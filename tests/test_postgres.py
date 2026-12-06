"""Real PostgreSQL integration, enabled only with a dedicated empty fixture database."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from aibotmanh.ai_connections import Selection, resolve_settings, save_selection
from aibotmanh.api import create_app
from aibotmanh.queue import DurableQueue
from aibotmanh.storage import PostgresTarget, SCHEMA_VERSION, connect, initialize, schema_version
from scripts.backup_database import backup
from scripts.migrate_to_postgres import migrate


@unittest.skipUnless(os.getenv('AIBOTMANH_POSTGRES_TEST_URL'), 'Requires a dedicated empty PostgreSQL fixture database')
class PostgresIntegrationTests(unittest.TestCase):
    def test_workspace_import_chat_queue_budget_permissions_and_knowledge(self):
        target = PostgresTarget(os.environ['AIBOTMANH_POSTGRES_TEST_URL'])
        source = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'fixture.db'
        owner = secrets.token_urlsafe(32)
        api_key = secrets.token_urlsafe(32)
        self.enterContext(patch.dict(os.environ, {'APP_TOKEN': owner,
            'AIBOTMANH_PROVIDER_VAULT_KEY': secrets.token_urlsafe(32),
            'AIBOTMANH_VILAO_API_KEY': '', 'OPENCLAW_GATEWAY_TOKEN': ''}))
        auth = {'Authorization': f'Bearer {owner}'}
        initialize(source)
        save_selection(source, 1, Selection(mode='vilao_key', model='postgres-test-fixture', api_key=api_key))
        with TestClient(create_app(source), headers=auth) as old:
            other = old.post('/api/projects', json={'name': 'PostgreSQL second project'}).json()['id']
            editor = old.post('/api/projects/1/credentials', json={'role': 'editor', 'label': 'PostgreSQL fixture'}).json()['token']
            item = old.post('/api/knowledge?project_id=1', json={
                'title': 'Hồ sơ tiếng Việt', 'kind': 'reference', 'content': 'Đất phù sa cho cây trồng.',
                'source_label': 'Tài liệu thử nghiệm',
            }).json()
            confirmed = old.post(f"/api/knowledge/{item['id']}/review?project_id=1",
                                 json={'attestation': 'Nguồn fixture đã đối chiếu',
                                       'version_id': item['version_id'], 'decision': 'confirm'})
            self.assertEqual(confirmed.status_code, 200, confirmed.text)
            task = old.post('/api/tasks', json={'project_id': 1, 'request': 'Viết bản nháp thử nghiệm'}).json()['id']
            self.assertEqual(old.post(f'/api/tasks/{task}/enqueue?project_id=1',
                                      headers={'Idempotency-Key': 'pg-fixture-job'}, json={}).status_code, 202)
        incompatible = source.with_name('incompatible.sqlite')
        backup(source, incompatible)
        with connect(incompatible) as db:
            db.execute('ALTER TABLE memory ADD COLUMN unexpected TEXT')
        with self.assertRaisesRegex(ValueError, 'Schema columns differ'):
            migrate(incompatible, target)
        with connect(target, read_only=True) as db:
            self.assertIsNone(db.execute("SELECT to_regclass('public.projects')").fetchone()[0])
        copied = migrate(source, target)
        self.assertEqual(copied['projects'], 2)
        self.assertEqual(copied['ai_provider_keys'], 1)
        self.assertEqual(copied['jobs'], 1)
        with self.assertRaisesRegex(RuntimeError, 'target must be empty'):
            migrate(source, target)
        self.assertEqual(resolve_settings(target, 1).api_key, api_key)
        self.assertEqual(resolve_settings(source, 1).api_key, api_key)
        with connect(target) as db:
            self.assertEqual(db.execute('SHOW transaction_isolation').fetchone()[0], 'read committed')
            db.execute('BEGIN IMMEDIATE')
            db.execute('DROP TABLE chat_sheet_evidence')
            db.execute('DROP TABLE google_sheet_sources')
            db.execute('UPDATE aibotmanh_schema SET version=14 WHERE id=1')
        initialize(target)
        initialize(target)
        with connect(target, read_only=True) as db:
            self.assertEqual(db.execute('SHOW transaction_isolation').fetchone()[0], 'repeatable read')
            self.assertEqual(db.execute('SHOW transaction_read_only').fetchone()[0], 'on')
            self.assertEqual(schema_version(db), SCHEMA_VERSION)
            self.assertEqual(db.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
        with TestClient(create_app(target), headers=auth) as client:
            self.assertEqual(client.get('/ready').status_code, 200)
            new_source = client.post('/api/google-sheets/sources?project_id=1', json={
                'label': 'Sheets PostgreSQL fixture', 'cell_range': 'A1:C10',
                'url': 'https://docs.google.com/spreadsheets/d/synthetic_pg_sheets_fixture/edit?gid=0',
            })
            self.assertEqual(new_source.status_code, 201, new_source.text)
            self.assertEqual(client.get(f'/api/google-sheets/sources?project_id={other}').json()['sources'], [])
            self.assertEqual(client.post('/api/memory', json={'project_id': 1, 'content': 'nul\x00fixture'}).status_code, 422)
            restricted = {'Authorization': f'Bearer {editor}'}
            self.assertEqual(client.get(f'/api/memory?project_id={other}', headers=restricted).status_code, 404)
            for query in ('đất phù sa', 'dat phu sa'):
                found = client.get('/api/knowledge/search', params={'project_id': 1, 'q': query})
                self.assertEqual(found.status_code, 200, found.text)
                self.assertEqual(found.json()[0]['version_id'], item['version_id'])
            search_other = client.get('/api/knowledge/search', params={'project_id': other, 'q': 'đất'})
            self.assertEqual(search_other.json(), [])
            self.assertGreater(client.post('/api/projects', json={'name': 'Third project'}).json()['id'], other)
            with connect(target) as db:
                db.execute('INSERT INTO project_budgets(project_id,request_limit,output_token_limit) VALUES(1,1,2000)')
            fixture = MagicMock()
            fixture.open.return_value.__enter__.return_value.read.return_value = json.dumps({
                'choices': [{'message': {'content': 'POSTGRESQL MODEL FIXTURE'}}],
                'usage': {'prompt_tokens': 4, 'completion_tokens': 3},
            }).encode()
            with patch('aibotmanh.providers.urllib.request.build_opener', return_value=fixture):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    chat = pool.submit(client.post, '/api/chat?project_id=1', json={'message': 'Fixture Chat'})
                    worker = pool.submit(client.post, '/api/worker/run-once?project_id=1')
                    responses = (chat.result(timeout=15), worker.result(timeout=15))
            self.assertEqual(fixture.open.call_count, 1, [response.text for response in responses])
            self.assertEqual(client.get('/api/budget?project_id=1').json()['requests'], 1)
            self.assertEqual(len(client.get('/api/usage?project_id=1').json()), 1)
            self.assertEqual(client.post('/api/system-checks?project_id=1').status_code, 200)
            self.assertEqual(client.delete(f"/api/knowledge/{item['id']}?project_id=1").status_code, 200)
            self.assertEqual(client.get('/api/knowledge/search', params={'project_id': 1, 'q': 'đất'}).json(), [])
            task = client.post('/api/tasks', json={'project_id': other, 'request': 'Queue dispatch fixture'}).json()['id']
            queue = DurableQueue(target)
            queued = queue.enqueue(task, other, 'pg-claim-fixture')
            with ThreadPoolExecutor(max_workers=4) as pool:
                claimed = [job for job in pool.map(lambda idx: queue.claim(f'worker-{idx}', other), range(4)) if job]
            self.assertEqual([job['id'] for job in claimed], [queued['job_id']])
            with connect(target) as db:
                db.execute('BEGIN IMMEDIATE')
                queue.dispatch(db, claimed[0])
                db.execute('UPDATE jobs SET lease_until=0 WHERE id=?', (queued['job_id'],))
            self.assertFalse(queue.heartbeat(claimed[0]))
            self.assertIsNone(queue.claim('replacement-worker', other))
            with connect(target, read_only=True) as db:
                state = db.execute('SELECT status,error_code FROM jobs WHERE id=?', (queued['job_id'],)).fetchone()
                self.assertEqual(tuple(state), ('blocked', 'lease_expired_after_dispatch_review_usage'))
            retry = client.post(f'/api/tasks/{task}/enqueue?project_id={other}', json={},
                                headers={'Idempotency-Key': 'pg-retry-fixture'})
            self.assertEqual(retry.status_code, 409)
