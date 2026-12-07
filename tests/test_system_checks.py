import json
import os
from pathlib import Path
import secrets
import tempfile
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from aibotmanh.ai_connections import Selection, save_selection
from aibotmanh.api import create_app
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from aibotmanh.system_checks import SystemCheckService, inspect_project


class SystemCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'checks.db'
        env={k:v for k,v in os.environ.items() if not k.startswith(('APP_TOKEN','LLM_','OPENAI_'))}
        env['APP_TOKEN']='auditor-test-only-'+'a'*32
        self.env=patch.dict(os.environ,env,clear=True);self.env.start();self.addCleanup(self.env.stop)
        self.client=TestClient(create_app(self.path));self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        self.client.headers['Authorization']='Bearer '+env['APP_TOKEN'];self.project=1
        self.url='/api/system-checks?project_id=1'

    def test_read_only_snapshot_does_not_change_business_data_or_budgets(self):
        with connect(self.path) as db:
            before='\n'.join(db.iterdump())
        with patch('socket.create_connection',side_effect=AssertionError('No network allowed')):
            report=inspect_project(self.path,1)
        self.assertEqual(report['mode'],'deterministic_read_only')
        self.assertIn({'code':'model_not_configured','status':'warning','count':1},report['checks'])
        with connect(self.path) as db:
            self.assertEqual(before,'\n'.join(db.iterdump()))

    def test_auditor_checks_saved_project_model_without_network(self):
        with patch.dict(os.environ, {PROVIDER_VAULT_KEY: secrets.token_urlsafe(32)}):
            save_selection(self.path, 1, Selection(mode='vilao_key', model='fixture-model',
                                                    api_key='provider-fixture-' + 'v' * 32))
            with patch('socket.create_connection', side_effect=AssertionError('No network allowed')):
                report = inspect_project(self.path, 1)
        self.assertIn({'code': 'model_not_configured', 'status': 'passed', 'count': 0}, report['checks'])

    def test_current_runtime_report_excludes_other_api_and_standalone_auditors(self):
        now = time.time()
        for offset, runtime_instance in ((90, None), (45, 'b' * 32)):
            with patch('aibotmanh.system_checks.time.time', return_value=now - offset):
                SystemCheckService(self.path).run(1, runtime_instance=runtime_instance)
        with patch.dict(os.environ, {'AIBOTMANH_RUN_MODE': 'local-test', 'AIBOTMANH_INSTANCE_ID': 'a' * 32}):
            with TestClient(create_app(self.path), headers=dict(self.client.headers)) as runtime:
                current_url = self.url + '&current_runtime=true'
                self.assertEqual(runtime.get(current_url).json(), [])
                new = runtime.post(self.url)
                self.assertEqual(new.status_code, 200)
                current = runtime.get(current_url).json()
                self.assertEqual([row['id'] for row in current], [new.json()['id']])
                self.assertNotIn('runtime_instance', current[0]['report'])
                self.assertEqual(len(runtime.get(self.url).json()), 3)

    def test_workspace_apis_without_explicit_runtime_ids_get_separate_audit_contexts(self):
        with patch.dict(os.environ, {'AIBOTMANH_RUN_MODE': 'workspace', 'AIBOTMANH_INSTANCE_ID': ''}), \
                TestClient(create_app(self.path), headers=dict(self.client.headers)) as first, \
                TestClient(create_app(self.path), headers=dict(self.client.headers)) as second:
            self.assertEqual(first.post(self.url).status_code, 200)
            current_url = self.url + '&current_runtime=true'
            self.assertEqual(len(first.get(current_url).json()), 1)
            self.assertEqual(second.get(current_url).json(), [])

    def test_findings_are_scoped_sanitized_and_persist_after_restart(self):
        self.client.post('/api/projects',json={'name':'OTHER CHECK TEST'})
        task=self.client.post('/api/tasks',json={'project_id':1,'request':'AUDIT TEST'}).json()['id']
        with connect(self.path) as db:
            db.execute('INSERT INTO memory(project_id,content) VALUES(1,?)',(os.environ['APP_TOKEN'],))
            db.execute("INSERT INTO memory(project_id,content) VALUES(2,'OTHER PRIVATE TEST')")
            db.execute("UPDATE tasks SET status='running',started_at=? WHERE id=?",(time.time()-400,task))
        response=self.client.post(self.url)
        self.assertEqual(response.status_code,200,response.text)
        self.assertNotIn(os.environ['APP_TOKEN'],response.text)
        self.assertNotIn('OTHER PRIVATE TEST',response.text)
        result={c['code']:c for c in response.json()['checks']}
        self.assertEqual(result['stored_sensitive_content']['count'],1)
        self.assertEqual(result['stalled_synchronous_runs']['count'],1)
        with TestClient(create_app(self.path)) as restarted:
            rows=restarted.get(self.url,headers=dict(self.client.headers)).json()
        self.assertEqual(rows[0]['id'],response.json()['id'])
        self.assertEqual(rows[0]['report']['status'],'attention')

    def test_project_credentials_cannot_run_checks_or_read_other_project_reports(self):
        self.client.post(self.url)
        self.client.post('/api/projects',json={'name':'OTHER AUDIT TEST'})
        key=self.client.post('/api/projects/2/credentials',json={'label':'TEST','role':'editor'}).json()['token']
        self.assertEqual(self.client.get(self.url,headers={'Authorization':'Bearer '+key}).status_code,404)
        self.assertEqual(self.client.post('/api/system-checks?project_id=2',headers={'Authorization':'Bearer '+key}).status_code,403)
        self.assertEqual(self.client.get('/api/system-checks?project_id=2',headers={'Authorization':'Bearer '+key}).json(),[])
        self.assertEqual(self.client.get(self.url,headers={'Authorization':'wrong'}).status_code,401)
        self.assertEqual(self.client.post(self.url).status_code,429)

    def test_truncation_is_incomplete_not_clean_bill_of_health(self):
        with connect(self.path) as db:
            db.executemany("INSERT INTO memory(project_id,content) VALUES(1,?)", [('BOUNDED TEST',)]*101)
        report=inspect_project(self.path,1)
        self.assertFalse(report['coverage']['complete'])
        self.assertIn('memory',report['coverage']['truncated_tables'])
        self.assertIn('content_scan_incomplete',[c['code'] for c in report['checks']])

    def test_v5_migration_preserves_source_and_budget_without_granting_permissions(self):
        with connect(self.path) as db:
            db.execute('PRAGMA user_version=5')
            db.execute('DROP TABLE system_check_reports')
            db.execute('INSERT INTO project_budgets(project_id,request_limit,output_token_limit) VALUES(1,7,42)')
        initialize(self.path)
        with connect(self.path) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
            self.assertEqual(tuple(db.execute('SELECT request_limit,output_token_limit FROM project_budgets WHERE project_id=1').fetchone()),(7,42))
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_corrupted_blob_is_incomplete_and_does_not_crash_or_expose_content(self):
        task=self.client.post('/api/tasks',json={'project_id':1,'request':'TEST'}).json()['id']
        with connect(self.path) as db:
            db.execute("INSERT INTO artifact_versions(id,project_id,task_id,version,kind,content,content_hash) VALUES('corrupt',1,?,1,'draft',?,'wrong')",(task,b'CORRUPT PRIVATE TEST'))
        response=self.client.post(self.url)
        self.assertEqual(response.status_code,200)
        self.assertFalse(response.json()['coverage']['complete'])
        self.assertNotIn('CORRUPT PRIVATE TEST',response.text)
        self.assertIn('invalid_stored_content_type',[c['code'] for c in response.json()['checks']])

    def test_cli_checks_existing_database_without_model_and_persists_results(self):
        result=subprocess.run([sys.executable,'scripts/system_auditor.py','--project-id','1','--once'],env={**os.environ,'DB_PATH':str(self.path)},capture_output=True,text=True)
        self.assertEqual(result.returncode,2,result.stderr)  # Missing model is an observed warning.
        output=json.loads(result.stdout)
        self.assertEqual(output['agent'],'system_auditor')
        self.assertNotIn(os.environ['APP_TOKEN'],result.stdout)
        self.assertEqual(len(self.client.get(self.url).json()),1)
