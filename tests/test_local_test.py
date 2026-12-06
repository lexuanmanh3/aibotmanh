from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from aibotmanh.api import create_app
from aibotmanh.local_test import LaunchError, LaunchOptions, LocalTestServer, prepare_environment
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY
from aibotmanh.providers import ModelSettings, VILAO_BASE_URL, VILAO_CHAT_KEY


def free_port():
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));return probe.getsockname()[1]


class LocalTestTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.db'
        self.base={k:v for k,v in os.environ.items() if not k.startswith(('APP_TOKEN','LLM_','OPENAI_'))}

    def options(self,**extra):
        return LaunchOptions(port=free_port(),db_path=self.path,auto_audit=False,auto_worker=False,enable_vimicro=False,**extra)

    def test_environment_isolated_no_model_fixture_or_silent_owner_override(self):
        original={**self.base,'APP_TOKEN':'OWNER-TEST-FIXTURE-'+'a'*32,'DB_PATH':'must-not-touch.db','OPENAI_API_KEY':'synthetic-private-value','LLM_MODEL':'private-model',
                  'AIBOTMANH_DATABASE_URL':'postgresql://fixture.invalid/never-use-from-launcher'}
        env=prepare_environment(self.options(),original)
        self.assertEqual(env['APP_TOKEN'],original['APP_TOKEN'])
        self.assertEqual(env['DB_PATH'],str(self.path.resolve()))
        self.assertNotIn('LLM_MODEL',env);self.assertNotIn('OPENAI_API_KEY',env)
        self.assertNotIn('AIBOTMANH_DATABASE_URL',env)
        self.assertEqual(original['DB_PATH'],'must-not-touch.db')
        self.assertEqual(len(env['AIBOTMANH_INSTANCE_ID']),32)
        with self.assertRaises(LaunchError):prepare_environment(self.options(),{**self.base,'APP_TOKEN':'short'})
        for token in ('x'*32+'\nextra','x'*32+'é','x'*32+' space'):
            with self.assertRaises(LaunchError):prepare_environment(self.options(),{**self.base,'APP_TOKEN':token})
        for bad_port in (0,True,70000):
            with self.assertRaises(LaunchError):prepare_environment(LaunchOptions(port=bad_port),self.base)
        inherited=prepare_environment(self.options(model_mode='inherit'),{**self.base,'LLM_PROVIDER':'openai-compatible','LLM_MODEL':'fixture-model','LLM_BASE_URL':'http://127.0.0.1:9999/v1'})
        self.assertEqual(inherited['LLM_MODEL'],'fixture-model')

    def test_explicit_provider_validates_child_mapping_without_global_secret_mutation(self):
        before=dict(os.environ)
        option=self.options(model_mode='openai-compatible',model=' fixture-model \n',base_url=' http://127.0.0.1:9999/v1 \n',api_key=' test-key \n')
        env=prepare_environment(option,self.base)
        self.assertEqual(env['LLM_PROVIDER'],'openai-compatible')
        self.assertEqual(env['LLM_MODEL'],'fixture-model')
        self.assertEqual(env['LLM_BASE_URL'],'http://127.0.0.1:9999/v1')
        self.assertEqual(env['LLM_API_KEY'],'test-key')
        self.assertEqual(dict(os.environ),before)
        option.model='';option.api_key='SYNTHETIC SECRET TEST'
        with self.assertRaises(LaunchError) as caught:prepare_environment(option,self.base)
        self.assertNotIn(option.api_key,str(caught.exception))

    def test_vilao_launcher_uses_fixed_endpoint_and_session_key(self):
        key = "vilao-launcher-fixture-key-only"
        option = self.options(model_mode="vilao", model=" claude-opus-5 ",
                              base_url="https://ignored.example/v1", api_key=" " + key + " ")
        original = {"LLM_API_KEY": "generic-fixture", "VILAO_API_KEY": "coding-fixture-key"}
        environment = prepare_environment(option, original)
        self.assertNotIn("LLM_API_KEY", environment)
        self.assertNotIn(VILAO_CHAT_KEY, original)
        settings = ModelSettings.from_env(environment)
        self.assertEqual((settings.provider, settings.base_url, settings.model), ("vilao", VILAO_BASE_URL, "claude-opus-5"))
        self.assertEqual(settings.api_key, key)
        option.api_key = ""
        with self.assertRaisesRegex(LaunchError, "Thiếu khóa Vilao"):
            prepare_environment(option, original)
        self.assertEqual(ModelSettings.from_env(prepare_environment(option, {VILAO_CHAT_KEY: key})).api_key, key)

    def test_actual_child_identity_shutdown_persistence_and_no_secret_files(self):
        self.base.pop(PROVIDER_VAULT_KEY, None)
        if os.name != 'posix':
            self.base[PROVIDER_VAULT_KEY] = secrets.token_urlsafe(32)
        server=LocalTestServer(self.options(),self.base);self.addCleanup(server.stop)
        server.start()
        self.assertTrue(server.ready)
        self.assertEqual(server.request('/api/runtime')['instance_id'],server.instance_id)
        self.assertEqual(server.request('/api/settings?project_id=1')['runtime']['run_mode'],'local-test')
        self.assertFalse(server.request('/api/settings?project_id=1')['provider']['configured'])
        key='local-dashboard-provider-fixture'
        route='/api/ai-connections?project_id=1'
        sealed=server.request(route,{'mode':'vilao_key','model':'local-fixture-model','api_key':key},'PUT')
        self.assertEqual(sealed['saved_key_modes'],['vilao_key'])
        self.assertNotIn(key,str(sealed))
        if os.name == 'posix':
            key_file=self.path.with_name(self.path.name+'.provider-vault.key')
            self.assertEqual(key_file.stat().st_mode & 0o777,0o600)
        server.request('/api/memory',{'project_id':1,'content':'LOCAL TEST ONLY retained across restart'})
        token=server.token
        self.assertNotIn(token,str(server._children[0].args))
        with self.assertRaises(LaunchError):server.start()
        self.assertTrue(server.alive())
        server.stop();self.assertFalse(server.alive())
        restarted=LocalTestServer(self.options(),self.base);self.addCleanup(restarted.stop);restarted.start()
        self.assertNotEqual(token,restarted.token)
        self.assertTrue(restarted.request(route)['configured'])
        self.assertTrue(any('retained across restart' in row['content'] for row in restarted.request('/api/memory?project_id=1')))
        restarted.stop()
        for path in Path(self.temp.name).rglob('*'):
            if path.is_file():
                data=path.read_bytes()
                self.assertNotIn(token.encode(),data)
                self.assertNotIn(key.encode(),data)

    def test_occupied_port_does_not_attach_or_kill_other_service(self):
        for host in ('127.0.0.1','0.0.0.0'):
            with socket.socket() as occupied:
                occupied.bind((host,0));occupied.listen()
                server=LocalTestServer(LaunchOptions(port=occupied.getsockname()[1],db_path=self.path),self.base)
                with patch('aibotmanh.local_test.subprocess.Popen') as spawn,self.assertRaises(LaunchError):server.start()
                spawn.assert_not_called()
                self.assertFalse(self.path.exists())
                self.assertNotEqual(occupied.fileno(),-1)

    def test_wrong_instance_is_never_reported_ready(self):
        server=LocalTestServer(self.options(),self.base)
        child=Mock();child.poll.return_value=None
        with patch('aibotmanh.local_test.subprocess.Popen',return_value=child),patch.object(server,'request',return_value={'run_mode':'local-test','instance_id':'wrong'}),self.assertRaises(LaunchError):
            server.start(timeout=0.02)
        self.assertFalse(server.ready)
        child.terminate.assert_called_once()

    def test_stop_continues_after_child_oserror(self):
        server=LocalTestServer(self.options(),self.base)
        uvicorn_child=Mock();uvicorn_child.poll.return_value=None
        auditor_child=Mock();auditor_child.poll.return_value=None;auditor_child.terminate.side_effect=OSError('already gone')
        server._children=[uvicorn_child,auditor_child]
        server.stop()
        auditor_child.terminate.assert_called_once()
        uvicorn_child.terminate.assert_called_once()

    def test_stop_during_post_handshake_setup_never_returns_false_ready(self):
        server=LocalTestServer(self.options(),self.base)
        child=Mock();child.poll.return_value=None
        entered=threading.Event();release=threading.Event();outcomes=[]
        def request(path,*args):
            if path=='/api/runtime':return {'run_mode':'local-test','instance_id':server.instance_id}
            if path=='/ready':return {'status':'ready'}
            entered.set();release.wait(5);return []
        def start():
            try:server.start();outcomes.append('ready')
            except LaunchError:outcomes.append('stopped')
        with patch.object(server,'_spawn',return_value=child),patch.object(server,'request',side_effect=request):
            worker=threading.Thread(target=start);worker.start()
            try:
                self.assertTrue(entered.wait(3));server.stop()
            finally:release.set();worker.join(5)
        self.assertEqual(outcomes,['stopped']);self.assertFalse(server.ready)

    def test_source_bootstrap_preserves_existing_policy_and_runs_periodic_observer(self):
        option=LaunchOptions(port=free_port(),db_path=self.path,auto_audit=True,auto_worker=False,enable_vimicro=True)
        server=LocalTestServer(option,self.base);self.addCleanup(server.stop);server.start()
        self.assertEqual(server.request('/api/research/settings?project_id=1')['hosts'],['vimicro.vn'])
        deadline=time.monotonic()+6
        while time.monotonic()<deadline:
            if server.request('/api/system-checks?project_id=1'):break
            time.sleep(0.1)
        self.assertTrue(server.request('/api/system-checks?project_id=1'))
        server.request('/api/research/settings?project_id=1',{'hosts':['example.org'],'enabled':False,'attestation':'TEST customized policy'},'PUT')
        server.stop()
        second=LocalTestServer(LaunchOptions(port=free_port(),db_path=self.path,enable_vimicro=True,auto_audit=False,auto_worker=False),self.base)
        self.addCleanup(second.stop);second.start()
        self.assertEqual(second.request('/api/research/settings?project_id=1')['hosts'],['example.org'])
        self.assertFalse(second.request('/api/research/settings?project_id=1')['enabled'])

    def test_background_worker_processes_enqueued_task_automatically(self):
        class FixtureModel(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length','0')))
                body=json.dumps({'choices':[{'message':{'content':'AUTO WORKER TEST FIXTURE ONLY'}}],'usage':{'prompt_tokens':8,'completion_tokens':9}}).encode()
                self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            def log_message(self,*args):pass
        model=HTTPServer(('127.0.0.1',0),FixtureModel)
        thread=threading.Thread(target=model.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(model.shutdown(),model.server_close()))
        option=LaunchOptions(port=free_port(),db_path=self.path,model_mode='openai-compatible',model='auto-worker-fixture',
            base_url=f'http://127.0.0.1:{model.server_address[1]}/v1',enable_vimicro=False,auto_audit=False,auto_worker=True)
        server=LocalTestServer(option,self.base);self.addCleanup(server.stop);server.start()
        task_id=server.request('/api/tasks',{'project_id':1,'request':'AUTO WORKER FIXTURE'})['id']
        server.request(f'/api/tasks/{task_id}/enqueue?project_id=1',{'acknowledge_ambiguous_cost':False},extra_headers={'Idempotency-Key':'auto-worker-test-1'})
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            detail=server.request(f'/api/tasks/{task_id}?project_id=1')
            if detail['status']=='review':break
            time.sleep(0.15)
        self.assertEqual(detail['status'],'review')
        self.assertIn('AUTO WORKER TEST FIXTURE ONLY',detail['result'])
        server.stop()
        self.assertTrue(all(child.poll() is not None for child in server._children))

    def test_runtime_identity_requires_owner_and_contains_no_credentials(self):
        env={**self.base,'APP_TOKEN':'LOCAL OWNER TEST '+'z'*32,'AIBOTMANH_RUN_MODE':'local-test','AIBOTMANH_INSTANCE_ID':'1'*32}
        with patch.dict(os.environ,env,clear=True),TestClient(create_app(self.path)) as client:
            self.assertEqual(client.get('/api/runtime').status_code,401)
            client.headers['Authorization']='Bearer '+env['APP_TOKEN']
            for role in ('reader','editor'):
                key=client.post('/api/projects/1/credentials',json={'label':'TEST '+role,'role':role}).json()['token']
                self.assertEqual(client.get('/api/runtime',headers={'Authorization':'Bearer '+key}).status_code,403)
            response=client.get('/api/runtime')
            self.assertEqual(response.json()['instance_id'],'1'*32)
            self.assertNotIn(env['APP_TOKEN'],response.text)

    def test_task_detail_recovery_available_reflects_stale_run_and_active_job(self):
        from aibotmanh.storage import connect
        env={**self.base,'APP_TOKEN':'LOCAL RECOVERY TEST '+'r'*32}
        with patch.dict(os.environ,env,clear=True),TestClient(create_app(self.path)) as client:
            client.headers['Authorization']='Bearer '+env['APP_TOKEN']
            other=client.post('/api/projects',json={'name':'OTHER RECOVERY FIXTURE'}).json()['id']
            task_id=client.post('/api/tasks',json={'project_id':1,'request':'RECOVERY TEST FIXTURE'}).json()['id']
            self.assertFalse(client.get(f'/api/tasks/{task_id}?project_id=1').json()['recovery_available'])
            with connect(self.path) as db:
                db.execute("UPDATE tasks SET status='running',started_at=? WHERE id=?",(time.time(),task_id))
            self.assertFalse(client.get(f'/api/tasks/{task_id}?project_id=1').json()['recovery_available'])
            with connect(self.path) as db:
                db.execute("UPDATE tasks SET started_at=? WHERE id=?",(time.time()-305,task_id))
            self.assertTrue(client.get(f'/api/tasks/{task_id}?project_id=1').json()['recovery_available'])
            self.assertEqual(client.get(f'/api/tasks/{task_id}?project_id={other}').status_code,404)
            with connect(self.path) as db:
                db.execute("INSERT INTO jobs(id,project_id,task_id,status,idempotency_key,payload_hash,attempts,max_attempts,available_at) VALUES('job-rec',1,?,'running','k','h',1,3,0)",(task_id,))
            self.assertFalse(client.get(f'/api/tasks/{task_id}?project_id=1').json()['recovery_available'])
