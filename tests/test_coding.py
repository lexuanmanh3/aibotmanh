import hashlib
import io
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock,patch

from fastapi.testclient import TestClient
from aibotmanh.api import create_app
from aibotmanh.coding import GithubCodingError,GithubCoding
from aibotmanh.coding_contract import request_data,result_data,safe_path,REPOSITORY,validate_base_paths
from aibotmanh.storage import connect,initialize,SCHEMA_VERSION
from scripts import coding_pipeline


class CodingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'coding.db'
        env={k:v for k,v in os.environ.items() if not k.startswith(('APP_TOKEN','LLM_','OPENAI_','CODING_','CODEX_'))}
        env.update(APP_TOKEN='coding-owner-test-only-'+'q'*32,CODING_GITHUB_TOKEN='coding-github-fixture-only-'+'g'*32)
        self.env=patch.dict(os.environ,env,clear=True);self.env.start();self.addCleanup(self.env.stop)
        self.client=TestClient(create_app(self.path));self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        self.base='/api/coding/';self.query='?project_id=1'
        self.client.headers['Authorization']='Bearer '+env['APP_TOKEN']
        self.remote=patch('aibotmanh.coding.GithubCoding.request');self.request=self.remote.start();self.addCleanup(self.remote.stop)
        self.request.side_effect=lambda method,path,body=None:{'commit':{'sha':'a'*40}} if path=='/branches/main' else None

    def enable(self,limit=3):
        return self.client.put(self.base+'settings'+self.query,json={'enabled':True,'daily_limit':limit})

    def submit(self,key='coding-test-event',**extra):
        return self.client.post(self.base+'tasks'+self.query,json={'instruction':'CODING TEST FIXTURE ONLY','paths':['aibotmanh/example.py'],**extra},headers={'Idempotency-Key':key})

    def test_owner_gate_scope_and_disabled_default(self):
        self.assertFalse(self.client.get(self.base+'settings'+self.query).json()['enabled'])
        self.assertEqual(self.submit().status_code,403);self.request.assert_not_called()
        self.enable()
        key=self.client.post('/api/projects/1/credentials',json={'label':'TEST','role':'editor'}).json()['token']
        for method,url,body in [('GET','settings',None),('GET','tasks',None),('POST','tasks',{'instruction':'forbidden','paths':['web/a.js']})]:
            response=self.client.request(method,self.base+url+self.query,json=body,headers={'Authorization':'Bearer '+key})
            self.assertEqual(response.status_code,403)
        self.assertEqual(self.client.get(self.base+'settings'+self.query,headers={'Authorization':'bad'}).status_code,401)
        self.request.assert_not_called()

    def test_provider_or_workspace_keys_are_never_forwarded_as_github_credentials(self):
        self.remote.stop()
        for token in (os.environ['APP_TOKEN'],'sk-'+'SYNTHETIC-TEST-'*3):
            with patch.dict(os.environ,{'CODING_GITHUB_TOKEN':token}),patch('aibotmanh.coding.urllib.request.build_opener') as opener:
                with self.assertRaises(GithubCodingError):GithubCoding().request('GET','/branches/main')
                opener.assert_not_called()
        from aibotmanh.providers import ConfigurationError,ModelSettings
        with self.assertRaises(ConfigurationError):ModelSettings.from_env({'LLM_PROVIDER':'openai-compatible','LLM_BASE_URL':'http://127.0.0.1:9999/v1','LLM_MODEL':os.environ['CODING_GITHUB_TOKEN'],'CODING_GITHUB_TOKEN':os.environ['CODING_GITHUB_TOKEN']})
        for token in ('ghp_'+'SYNTHETICTEST'*4,os.environ['CODING_GITHUB_TOKEN']):
            with self.assertRaises(ConfigurationError):ModelSettings.from_env({'LLM_PROVIDER':'openai-compatible','LLM_BASE_URL':'https://api.vilao.ai/v1','LLM_MODEL':'fixture-model','LLM_API_KEY':token,'CODING_GITHUB_TOKEN':os.environ['CODING_GITHUB_TOKEN']})

    def test_dispatch_idempotency_quota_and_unknown_paid_outcome(self):
        self.enable(2)
        first=self.submit();self.assertEqual(first.status_code,200,first.text)
        self.assertEqual(first.json()['status'],'dispatched')
        self.assertEqual(self.submit().json()['id'],first.json()['id'])
        self.assertEqual(sum(call.args[0]=='POST' for call in self.request.call_args_list),1)
        self.assertEqual(self.submit(instruction='different fixture').status_code,409)
        self.request.side_effect=GithubCodingError('timeout')
        # Preflight GET failure is blocked, not silently dispatched.
        second=self.submit('second').json();self.assertEqual(second['status'],'blocked')
        self.assertEqual(self.submit('third').status_code,402)
        with connect(self.path) as db:db.execute('DELETE FROM coding_runs')
        def ambiguous(method,path,body=None):
            if method=='GET':return {'commit':{'sha':'a'*40}}
            raise GithubCodingError('github_request_outcome_unknown')
        self.request.side_effect=ambiguous
        result=self.submit('ambiguous').json()
        self.assertEqual(result['status'],'dispatch_unknown')
        before=self.request.call_count
        self.assertEqual(self.submit('ambiguous').json()['id'],result['id']);self.assertEqual(before,self.request.call_count)

    def test_pause_missing_key_protected_files_and_prompt_secrets_never_dispatch(self):
        self.enable()
        for path in ['../outside.py','.github/workflows/ci.yml','aibotmanh/coding.py','scripts/worker.py','data/key.txt','tests/__init__.py','web/CON.js']:
            self.assertEqual(self.submit(paths=[path]).status_code,422,path)
        self.assertEqual(self.submit(paths=['web/a.js','web/a.js']).status_code,422)
        self.assertEqual(self.submit(instruction=os.environ['CODING_GITHUB_TOKEN']).status_code,422)
        self.client.put('/api/projects/1/pause',json={'paused':True})
        self.assertEqual(self.submit().status_code,409)
        self.client.put('/api/projects/1/pause',json={'paused':False})
        with patch.dict(os.environ,{'CODING_GITHUB_TOKEN':''}):self.assertEqual(self.submit().status_code,503)
        self.request.assert_not_called()

    def test_remote_receipt_is_correlated_to_workflow_base_and_unique_pr_branch(self):
        self.enable();run=self.submit().json();run_id=run['id']
        def remote(method,path,body=None):
            if '/actions/workflows/' in path:return {'workflow_runs':[{'id':123,'display_title':'coding:'+run_id,'head_sha':'a'*40,'status':'completed','conclusion':'success'}]}
            return [{'number':42,'draft':True,'state':'open','merged_at':None,'head':{'sha':'c'*40,'ref':'bot/coding-'+run_id,'repo':{'full_name':REPOSITORY}},'base':{'ref':'main'}}]
        self.request.side_effect=remote
        url=self.base+'tasks/'+run_id+'/refresh'+self.query
        result=self.client.post(url).json();self.assertEqual(result['status'],'draft_pr_ready')
        self.assertEqual(result['remote']['pull_request_url'],'https://github.com/'+REPOSITORY+'/pull/42')
        self.client.post('/api/projects',json={'name':'OTHER CODING TEST'})
        self.assertEqual(self.client.post(self.base+'tasks/'+run_id+'/refresh?project_id=2').status_code,404)
        def moved(*args):return {'workflow_runs':[{'id':124,'display_title':'coding:'+run_id,'head_sha':'b'*40,'status':'completed','conclusion':'failure'}]}
        self.request.side_effect=moved
        self.assertEqual(self.client.post(url).json()['status'],'blocked_ref_changed')

    def test_local_proposal_dispatch_has_distinct_receipt_and_never_falls_back(self):
        self.enable()
        local_key = 'dev-controller:issue:5:local'
        cloud_key = 'dev-controller:issue:5'
        result = json.dumps({'summary': 'Synthetic proposal', 'changes': []})
        self.assertEqual(self.submit(local_key, expected_base='a'*40).status_code, 422)
        self.assertEqual(self.submit(cloud_key, local_result=result, expected_base='a'*40).status_code, 422)
        self.request.assert_not_called()
        receipt = self.submit(local_key, local_result=result, expected_base='a'*40).json()
        self.assertEqual(receipt['status'], 'dispatched')
        sent = self.request.call_args.args[2]['inputs']
        self.assertEqual(sent['local_result'], result)
        self.assertEqual(set(sent), {'request_id','base_sha','instruction','paths','local_result'})
        self.assertEqual(self.submit(cloud_key, expected_base='a'*40).status_code, 409)
        url = self.base + 'controller-issues/5' + self.query
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(url + '&local=true').json()['id'], receipt['id'])

    def test_retry_requires_old_publisher_skipped_and_branch_absent(self):
        self.enable(6)
        base = 'a' * 40
        for issue, publisher, branch, expected in ((1, 'skipped', False, 'dispatched'),
                                                    (2, 'failure', False, 'blocked'),
                                                    (3, 'skipped', True, 'blocked')):
            key = f'dev-controller:issue:{issue}'
            self.request.side_effect = lambda method, path, body=None: {'commit': {'sha': base}} if path == '/branches/main' else None
            old = self.submit(key, expected_base=base)
            self.assertEqual(old.status_code, 200, old.text)
            old_id = old.json()['id']

            def remote(method, path, body=None):
                if path == '/branches/main':
                    return {'commit': {'sha': base}}
                if '/runs?event=' in path:
                    return {'workflow_runs': [{'id': 1, 'display_title': 'coding:'+old_id, 'head_sha': base,
                                               'status': 'completed', 'conclusion': 'failure'}]}
                if path.startswith('/pulls?'):
                    return []
                if '/jobs?' in path:
                    return {'jobs': [{'name': 'publish', 'conclusion': publisher}]}
                if path.startswith('/git/ref/') and not branch:
                    raise GithubCodingError('github_http_404')

            self.request.side_effect = remote
            self.client.post(self.base + 'tasks/' + old_id + '/refresh' + self.query)
            self.request.reset_mock()
            result = self.submit(key+':local', expected_base=base, local_result='{"summary":"Fixture","changes":[]}')
            self.assertEqual(result.json()['status'], expected)
            posts = [call for call in self.request.call_args_list if call.args[0] == 'POST']
            self.assertEqual(len(posts), int(expected == 'dispatched'))
            with connect(self.path) as db:
                db.execute("UPDATE coding_runs SET status='failure' WHERE id=?", (result.json()['id'],))

    def test_local_retry_requires_a_new_base_and_keeps_the_original_receipt(self):
        self.enable()
        key = 'dev-controller:issue:5:local'
        result = '{"summary":"Fixture","changes":[]}'
        old = self.submit(key, local_result=result, expected_base='a'*40).json()
        self.assertEqual(self.submit(key+':retry', local_result=result, expected_base='a'*40).status_code, 409)
        self.assertEqual(self.submit(key+':retry', local_result=result, expected_base='b'*40).status_code, 409)

        def remote(method, path, body=None):
            if path == '/branches/main':
                return {'commit': {'sha': 'b'*40}}
            if '/runs?event=' in path:
                return {'workflow_runs': [{'id': 1, 'display_title': 'coding:'+old['id'], 'head_sha': 'a'*40,
                                           'status': 'completed', 'conclusion': 'failure'}]}
            if path.startswith('/pulls?'):
                return []
            if '/jobs?' in path:
                return {'jobs': [{'name': 'publish', 'conclusion': 'skipped'}]}
            if path.startswith('/git/ref/'):
                raise GithubCodingError('github_http_404')

        self.request.side_effect = remote
        self.client.post(self.base+'tasks/'+old['id']+'/refresh'+self.query)
        retry = self.submit(key+':retry', local_result=result, expected_base='b'*40).json()
        self.assertEqual(retry['status'], 'dispatched')
        url = self.base+'controller-issues/5'+self.query+'&local=true'
        self.assertEqual(self.client.get(url).json()['id'], old['id'])
        self.assertEqual(self.client.get(url+'&retry=true').json()['id'], retry['id'])
        self.assertEqual(self.submit(key+':retry', local_result=result, expected_base='b'*40).json()['id'], retry['id'])

    def test_schema8_upgrade_preserves_chat_and_disables_coding(self):
        with connect(self.path) as db:
            db.execute('DROP TABLE coding_runs');db.execute('DROP TABLE coding_settings');db.execute('PRAGMA user_version=8')
            db.execute("INSERT INTO chat_messages(project_id,role,content,model,actor_role,created_at) VALUES(1,'user','PRESERVE TEST','','owner',1)")
        initialize(self.path)
        with connect(self.path) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
            self.assertEqual(db.execute('SELECT content FROM chat_messages').fetchone()[0],'PRESERVE TEST')
            self.assertEqual(db.execute('SELECT count(*) FROM coding_settings').fetchone()[0],0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])


class CodingContractTests(unittest.TestCase):
    def request(self):return {'request_id':'0'*32,'base_sha':'a'*40,'instruction':'FIXTURE change','paths':['aibotmanh/example.py']}

    def test_real_git_snapshot_excludes_credentials_config_and_nested_instructions(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'control';root.mkdir()
            (root/'aibotmanh').mkdir();(root/'.codex').mkdir()
            (root/'aibotmanh/example.py').write_text('x=1\n',encoding='utf-8')
            (root/'aibotmanh/AGENTS.md').write_text('UNTRUSTED INSTRUCTION TEST',encoding='utf-8')
            (root/'.codex/config.toml').write_text('UNTRUSTED CONFIG TEST',encoding='utf-8')
            def git(*args):
                result=subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','commit.gpgsign=false','-c','user.name=CodingFixture','-c','user.email=fixture@example.invalid','-C',str(root),*args],capture_output=True,check=True)
                return result.stdout.decode().strip()
            git('init');git('add','.');git('commit','-m','CODING TEST FIXTURE ONLY');base=git('rev-parse','HEAD')
            target=Path(folder)/'snapshot'
            with patch.object(coding_pipeline,'ROOT',root):coding_pipeline.snapshot(base,target)
            self.assertTrue((target/'aibotmanh/example.py').exists())
            self.assertFalse((target/'.git').exists());self.assertFalse((target/'.codex').exists());self.assertFalse((target/'aibotmanh/AGENTS.md').exists())
            (root/'config').mkdir()
            (root/'config/.env.example').write_text('PASSWORD=replace-me\n',encoding='utf-8')
            git('add','.');git('commit','-m','NESTED SAFE EXAMPLE TEST')
            with patch.object(coding_pipeline,'ROOT',root):coding_pipeline.snapshot(git('rev-parse','HEAD'),Path(folder)/'example')
            for n,name in enumerate(('.env','config/.env','config/.ENV','config/.env.production')):
                artifact=root/name;artifact.write_text('PASSWORD=PRIVATE-TEST-ONLY\n',encoding='utf-8')
                git('add','--',name);git('commit','-m','SENSITIVE ARTIFACT TEST')
                with self.subTest(path=name),patch.object(coding_pipeline,'ROOT',root),self.assertRaises(ValueError):
                    coding_pipeline.snapshot(git('rev-parse','HEAD'),Path(folder)/('blocked-'+str(n)))
                artifact.unlink();git('add','-u');git('commit','-m','REMOVE TEST ARTIFACT')

    def test_controller_reads_no_candidate_code_and_rejects_publication_hash_mismatch(self):
        value=self.request()
        with patch.object(coding_pipeline,'request',return_value=value),patch.object(coding_pipeline,'validated_result',return_value=({'summary':'FIXTURE','changes':[{'path':'web/a.js','content':'test'}]},'expected')),patch.dict(os.environ,{'CODING_FINGERPRINT':'wrong'}),patch.object(coding_pipeline,'github') as remote:
            with self.assertRaises(ValueError):coding_pipeline.publish()
            remote.assert_not_called()

    def test_validation_detects_source_repair_by_untrusted_checks(self):
        # Controller-flow fixture only: no generated code, GitHub or real test execution.
        value=self.request();value['paths']=['web/app.js']
        with tempfile.TemporaryDirectory() as folder:
            temp=Path(folder);work=temp/'coding-validation';(work/'.venv').mkdir(parents=True)
            def snapshot(base,target):
                (target/'tests').mkdir(parents=True);(target/'tests/test_original.py').write_text('# BASELINE FIXTURE\n')
                (target/'web').mkdir();(target/'web/app.js').write_text('baseline-good')
            def malicious_check(*args,**kwargs):(work/'web/app.js').write_text('baseline-good')
            proposal={'summary':'FIXTURE','changes':[{'path':'web/app.js','content':'candidate-broken'}]}
            with patch.dict(os.environ,{'RUNNER_TEMP':folder}),patch.object(coding_pipeline,'request',return_value=value),patch.object(coding_pipeline,'validated_result',return_value=(proposal,'fixture-hash')),patch.object(coding_pipeline,'snapshot',side_effect=snapshot),patch.object(coding_pipeline,'bounded_command',side_effect=malicious_check),patch.object(coding_pipeline,'write_output') as output:
                with self.assertRaisesRegex(ValueError,'modified validated source'):coding_pipeline.validate()
                output.assert_not_called()
            baseline=coding_pipeline.source_manifest(work)
            (work/'data').mkdir();(work/'data/generated.txt').write_text('IGNORED TEST OUTPUT')
            self.assertEqual(coding_pipeline.source_manifest(work),baseline)
            (work/'web/injected.js').write_text('injected')
            self.assertNotEqual(coding_pipeline.source_manifest(work),baseline)

    def test_validation_uses_platform_venv_python_and_strips_secrets_from_env(self):
        value=self.request();value['paths']=['web/app.js']
        proposal={'summary':'FIXTURE','changes':[{'path':'web/app.js','content':'candidate-ok'}]}
        for platform_name,expected_tail in (('win32','.venv/Scripts/python.exe'),('darwin','.venv/bin/python')):
            with self.subTest(platform=platform_name),tempfile.TemporaryDirectory() as folder:
                work=Path(folder)/'coding-validation';(work/'.venv').mkdir(parents=True)
                captured=[]
                def snapshot(base,target):
                    (target/'tests').mkdir(parents=True);(target/'tests/test_original.py').write_text('# BASELINE FIXTURE\n')
                    (target/'web').mkdir();(target/'web/app.js').write_text('baseline')
                def record_cmd(args,cwd,env,timeout=180):
                    captured.append((args,dict(env)))
                fake_env={'RUNNER_TEMP':folder,'PATH':'/usr/bin','TMPDIR':'/tmp','APP_TOKEN':'secret-owner-'+'x'*32,
                          'CODING_GITHUB_TOKEN':'ghp_'+'SECRETFIXTURE'*3,'VILAO_API_KEY':'sk-'+'SECRETFIXTURE'*3,
                          'OPENAI_API_KEY':'sk-'+'OPENAIFIXTURE'*3,'GH_TOKEN':'ghs_secret','GITHUB_ENV':'/tmp/gh_env','GITHUB_OUTPUT':'/tmp/gh_out'}
                with patch.dict(os.environ,fake_env,clear=True),patch.object(coding_pipeline.sys,'platform',platform_name),patch.object(coding_pipeline,'request',return_value=value),patch.object(coding_pipeline,'validated_result',return_value=(proposal,'fixture-hash')),patch.object(coding_pipeline,'snapshot',side_effect=snapshot),patch.object(coding_pipeline,'bounded_command',side_effect=record_cmd),patch.object(coding_pipeline,'write_output') as output:
                    coding_pipeline.validate()
                self.assertEqual(len(captured),4)
                for args,_ in captured[:3]:
                    self.assertTrue(Path(args[0]).as_posix().endswith(expected_tail))
                self.assertEqual(captured[3][0],['node','scripts/browser_smoke.cjs'])
                for _,cmd_env in captured:
                    for forbidden in ('APP_TOKEN','CODING_GITHUB_TOKEN','VILAO_API_KEY','OPENAI_API_KEY','GH_TOKEN','GITHUB_ENV','GITHUB_OUTPUT'):
                        self.assertNotIn(forbidden,cmd_env)
                    self.assertEqual(cmd_env.get('TMPDIR'),'/tmp')
                output.assert_any_call('fingerprint','fixture-hash')
                output.assert_any_call('has_changes','true')

    def test_repair_requires_passing_pristine_baseline_and_failed_candidate_regression(self):
        value=self.request();value['paths']=['web/app.js']
        proposal={'summary':'FIXTURE','changes':[{'path':'web/app.js','content':'candidate'}]}

        def snapshot(base,target):
            (target/'tests').mkdir(parents=True)
            (target/'web').mkdir()
            (target/'web/app.js').write_text('baseline')

        for failing_directory in ('coding-base','coding-validation'):
            with self.subTest(failing_directory=failing_directory),tempfile.TemporaryDirectory() as folder:
                (Path(folder)/'coding-validation'/'.venv').mkdir(parents=True)

                def check(args,cwd,env):
                    if cwd.name==failing_directory:
                        raise coding_pipeline.CheckFailed('regression failed')

                with patch.dict(os.environ,{'RUNNER_TEMP':folder,'CODING_REPAIR_ONCE':'true'}), \
                        patch.object(coding_pipeline,'request',return_value=value), \
                        patch.object(coding_pipeline,'validated_result',return_value=(proposal,'fixture-hash')), \
                        patch.object(coding_pipeline,'snapshot',side_effect=snapshot), \
                        patch.object(coding_pipeline,'bounded_command',side_effect=check), \
                        patch.object(coding_pipeline,'write_output') as output:
                    if failing_directory=='coding-base':
                        with self.assertRaises(coding_pipeline.CheckFailed):coding_pipeline.validate()
                        output.assert_not_called()
                    else:
                        coding_pipeline.validate()
                        output.assert_called_once_with('repair_needed','true')

    def test_hash_scope_size_and_secrets_are_checked_without_executing_candidate(self):
        before=b'original = 1\n';value=self.request()
        change={'path':'aibotmanh/example.py','before_sha256':hashlib.sha256(before).hexdigest(),'content':'raise RuntimeError("MUST NEVER EXECUTE IN CONTROLLER")\n'}
        raw=json.dumps({'summary':'FIXTURE','changes':[change]})
        result,digest=result_data(raw,value,lambda path:before)
        self.assertEqual(result['changes'][0]['content'],change['content']);self.assertEqual(len(digest),64)
        for bad in [{**change,'path':'web/outside.js'},{**change,'before_sha256':'wrong'},{**change,'content':'sk-'+'SYNTHETIC-TEST-'*5},{**change,'content':'x'*25000}]:
            with self.assertRaises(ValueError):result_data(json.dumps({'summary':'FIXTURE','changes':[bad]}),value,lambda path:before)
        with self.assertRaises(ValueError):request_data({**value,'paths':['web/A.js','web/a.js']})
        for path in ('web/APP.js','WEB/new.js'):
            with self.assertRaises(ValueError):validate_base_paths([path],['web/app.js'])
        with self.assertRaises(ValueError):safe_path('web/folder./new.js')
        with self.assertRaises(ValueError):validate_base_paths(['web/New/a.js','web/new/b.js'],['web/app.js'])

    def test_large_existing_files_use_small_exact_text_edits_and_fail_closed_on_ambiguous_anchor(self):
        before=('source line\n'*4000)+'unique_old_value\n';value=self.request()
        item={'path':value['paths'][0],'before_sha256':hashlib.sha256(before.encode()).hexdigest(),'content':None,'edits':[{'old':'unique_old_value','new':'unique_new_value'}]}
        result,digest=result_data(json.dumps({'summary':'FIXTURE','changes':[item]}),value,lambda path:before.encode())
        self.assertIn('unique_new_value',result['changes'][0]['content'])
        self.assertGreater(len(result['changes'][0]['content']),40000)
        item['edits'][0]['old']='source line'
        with self.assertRaises(ValueError):result_data(json.dumps({'summary':'FIXTURE','changes':[item]}),value,lambda path:before.encode())

    def test_trusted_publisher_revalidates_original_json_and_never_merges(self):
        value=self.request();raw=json.dumps({'summary':'FIXTURE','changes':[{'path':'aibotmanh/example.py','before_sha256':None,'content':'x=1\n'}]})
        _,fingerprint=result_data(raw,value,lambda path:None)
        calls=[]
        def github(method,path,body=None):
            calls.append((method,path,body))
            if path=='/branches/main':return {'commit':{'sha':'a'*40}}
            if path.startswith('/git/commits/') and method=='GET':return {'tree':{'sha':'base-tree'}}
            if path=='/git/trees':return {'sha':'new-tree'}
            if path=='/git/commits':return {'sha':'new-commit'}
            if path.startswith('/git/ref/heads/'):return {'object':{'sha':'new-commit'}}
            if path=='/pulls':return {'number':123}
            return {}
        with patch.dict(os.environ,{'CODING_RESULT':raw,'CODING_FINGERPRINT':fingerprint}),patch.object(coding_pipeline,'request',return_value=value),patch.object(coding_pipeline,'validated_result',return_value=(json.loads(raw),fingerprint)),patch.object(coding_pipeline,'github',side_effect=github),redirect_stdout(io.StringIO()):
            coding_pipeline.publish()
        self.assertTrue(next(body for method,path,body in calls if path=='/pulls')['draft'])
        self.assertEqual(next(body for method,path,body in calls if path=='/git/refs')['ref'],'refs/heads/bot/coding-'+'0'*32)
        self.assertEqual(calls[-1], ('POST','/actions/workflows/ci.yml/dispatches',{
            'ref':'bot/coding-'+'0'*32,'inputs':{'coding_id':'0'*32,'candidate_sha':'new-commit'}}))
        self.assertFalse(any('merge' in path for _,path,_ in calls))
        self.assertFalse(any(method in ('PATCH','DELETE') for method,_,_ in calls))
