"""OAuth/transport fixtures with temporary SQLite. No external authorization or inference."""

import base64
import concurrent.futures
from contextlib import contextmanager
import io
import http.client
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from aibotmanh.ai_connections import Selection, probe, read_selection, resolve_settings, save_selection
from aibotmanh.api import create_app
from aibotmanh import oauth_connections as oauth, oauth_protocol as protocol
from aibotmanh.oauth_http import json_response
from aibotmanh.oauth_providers import ChatGPTResponsesProvider
from aibotmanh.oauth_vault import Vault
from aibotmanh.providers import ConfigurationError, ModelSettings, ProviderError
from aibotmanh.storage import SCHEMA_VERSION, connect, initialize
from scripts.backup_database import backup

ORIGIN = 'http://127.0.0.1:9480'
GOOGLE_ID = 'test-client-fixture.apps.googleusercontent.com'
GOOGLE_MODE = {'mode': 'vertex_oauth', 'model': 'gemini-fixture', 'cloud_project': 'cloud-fixture-project', 'location': 'global'}
OPENAI_MODE = {'mode': 'chatgpt_oauth', 'model': 'text-fixture'}
ACCESS = 'TEST-FIXTURE-access-' + 'u' * 32
REFRESH = 'TEST-FIXTURE-refresh-' + 'r' * 32
CODE = 'TEST-FIXTURE-authorization-code'


def google_tokens(**changes):
    return {'access_token': ACCESS, 'refresh_token': REFRESH, 'scope': protocol.GOOGLE_SCOPE,
            'expires_in': 3600, 'token_type': 'Bearer', **changes}


class OAuthTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / 'test.db'
        self.owner = 'test-owner-' + 'x' * 32
        flags = {'APP_TOKEN': self.owner, 'AIBOTMANH_OAUTH_ORIGIN': ORIGIN, 'AIBOTMANH_CHATGPT_OAUTH_ENABLED': '1',
                 'AIBOTMANH_GOOGLE_CLIENT_ID': GOOGLE_ID, 'AIBOTMANH_GOOGLE_CLIENT_SECRET': 'google-fixture-secret',
                 'AIBOTMANH_OAUTH_VAULT_KEY': base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
                 'LLM_PROVIDER': 'openai-compatible', 'LLM_BASE_URL': 'http://127.0.0.1:9999/v1', 'LLM_MODEL': 'legacy-fixture'}
        self.enterContext(patch.dict(os.environ, flags, clear=True))
        self.client = self.enterContext(TestClient(create_app(self.path), base_url=ORIGIN))
        self.headers = {'Authorization': 'Bearer ' + self.owner}
        self.api = '/api/ai-connections'
        self.project = self.client.get('/api/projects', headers=self.headers).json()[0]['id']
        self.other = self.client.post('/api/projects', headers=self.headers, json={'name': 'Other OAuth fixture'}).json()['id']

    def path_for(self, suffix='', project=None):
        return f'{self.api}{suffix}?project_id={self.project if project is None else project}'

    def select(self, value, project=None):
        response = self.client.put(self.path_for(project=project), headers=self.headers, json=value)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def start(self, project=None):
        response = self.client.post(self.path_for('/oauth/start', project), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        cookie = response.headers['set-cookie']
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=lax', cookie)
        self.assertIn('Max-Age=300', cookie)
        url = urlsplit(response.json()['authorize_url'])
        return url, {key: values[0] for key, values in parse_qs(url.query).items()}

    def callback(self, state, **fields):
        supplied = {'state': state, 'code': CODE, **fields}
        response = self.client.get(protocol.CALLBACK, params=supplied, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers['location'], self.api + '/oauth/done')
        self.assertEqual(response.headers['referrer-policy'], 'no-referrer')
        return response

    def connect_google(self, project=None):
        self.select(GOOGLE_MODE, project)
        url, args = self.start(project)
        self.assertEqual(url.netloc, 'accounts.google.com')
        self.assertEqual(args['scope'], protocol.GOOGLE_SCOPE)
        self.assertEqual(args['access_type'], 'offline')
        with patch('aibotmanh.oauth_protocol.json_response', return_value=google_tokens()) as exchange:
            self.callback(args['state'])
        request = exchange.call_args
        self.assertEqual(request.args[0], 'https://oauth2.googleapis.com/token')
        form = parse_qs(request.kwargs['data'].decode())
        self.assertEqual(form['client_id'], [GOOGLE_ID])
        self.assertEqual(form['code'], [CODE])
        self.assertEqual(form['redirect_uri'], [ORIGIN + protocol.CALLBACK])
        import hashlib
        challenge = base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'][0].encode()).digest()).decode().rstrip('=')
        self.assertEqual(challenge, args['code_challenge'])
        return args['state']

    def read(self, project=None):
        return self.client.get(self.path_for(project=project), headers=self.headers).json()

    def force_expiry(self, mode=protocol.VERTEX):
        vault = Vault()
        with connect(self.path) as db:
            row, tokens = oauth.read_tokens(db, self.project, mode, vault)
            tokens['expires_at'] = time.time() - 1
            aad = vault.aad('tokens', self.project, mode, row['token_id'])
            db.execute('UPDATE ai_oauth_tokens SET sealed=? WHERE project_id=?', (vault.seal(tokens, aad), self.project))

    def test_google_authorization_restart_encryption_project_roles_and_disconnect(self):
        state = self.connect_google()
        self.assertEqual(self.read()['status'], 'authorized_unverified')
        self.assertEqual(self.read(self.other)['mode'], 'legacy')
        with connect(self.path) as db:
            row = db.execute('SELECT * FROM ai_oauth_tokens').fetchone()
            self.assertNotIn(ACCESS.encode(), row['sealed'])
            self.assertNotIn(REFRESH.encode(), row['sealed'])
            self.assertEqual(db.execute('SELECT count(*) FROM ai_oauth_attempts').fetchone()[0], 0)
        self.assertNotIn(ACCESS.encode(), self.path.read_bytes())
        self.assertNotIn(REFRESH.encode(), self.path.read_bytes())
        self.assertNotIn(ACCESS, json.dumps(self.read()))
        self.assertNotIn(REFRESH, json.dumps(self.read()))
        initialize(self.path)
        settings = resolve_settings(self.path, self.project)
        self.assertEqual(settings.api_key, ACCESS)
        self.assertEqual(settings.provider, 'vertex')
        self.assertEqual(resolve_settings(self.path, self.other).provider, 'openai-compatible')
        for role in ('reader', 'editor'):
            credential = self.client.post(f'/api/projects/{self.project}/credentials', headers=self.headers,
                                          json={'label': 'Role fixture ' + role, 'role': role}).json()['token']
            headers = {'Authorization': 'Bearer ' + credential}
            self.assertEqual(self.client.get(self.path_for(), headers=headers).status_code, 200)
            self.assertEqual(self.client.get(self.path_for(project=self.other), headers=headers).status_code, 404)
            for method, path in (('POST', self.path_for('/oauth/start')), ('POST', self.path_for('/check')),
                                 ('DELETE', self.path_for()), ('PUT', self.path_for())):
                r = self.client.request(method, path, headers=headers, json=GOOGLE_MODE if method == 'PUT' else None)
                self.assertEqual(r.status_code, 403)
        with patch('aibotmanh.oauth_protocol.json_response') as network:
            self.callback(state)
            self.assertEqual(self.client.delete(self.path_for(), headers=self.headers).json()['upstream_revocation'], 'local_only')
            network.assert_not_called()
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM ai_oauth_tokens').fetchone()[0], 0)
        self.assertEqual(self.read()['status'], 'disconnected')

    def test_callback_requires_same_browser_owner_attempt_and_configuration(self):
        self.select(GOOGLE_MODE)
        _, args = self.start()
        with connect(self.path) as db:
            attempt = db.execute('SELECT * FROM ai_oauth_attempts').fetchone()
            self.assertNotEqual(attempt['state_hash'], args['state'])
            self.assertNotIn(args['state'].encode(), attempt['sealed'])
        with patch('aibotmanh.oauth_protocol.json_response') as network:
            with TestClient(self.client.app, base_url=ORIGIN) as another_browser:
                another_browser.get(protocol.CALLBACK, params={'state':args['state'], 'code':CODE})
            with patch.dict(os.environ, {'APP_TOKEN':'replacement-fixture-owner-' + 'y' * 32}):
                direct = protocol.new_pkce()['state']
                self.callback(direct)
                self.callback(args['state'])
            self.select({'mode':'disabled'})
            self.callback(args['state'])
            network.assert_not_called()
        self.assertEqual(self.read()['status'], 'disconnected')

    def test_callback_expiry_denial_duplicates_and_late_completion_are_safe(self):
        self.select(GOOGLE_MODE)
        _, expired = self.start()
        with connect(self.path) as db:
            db.execute('UPDATE ai_oauth_attempts SET expires_at=1')
        with patch('aibotmanh.oauth_protocol.json_response') as network:
            self.callback(expired['state'])
            _, denied = self.start()
            self.callback(denied['state'], error='access_denied')
            self.callback(denied['state'])
            _, duplic = self.start()
            self.client.get(protocol.CALLBACK, params=[('state', duplic['state']), ('code', CODE), ('code', 'duplicate')])
            network.assert_not_called()
        _, pending = self.start()
        def switched(*_args, **_kwargs):
            save_selection(self.path, self.project, Selection(mode='disabled'))
            return google_tokens()
        with patch('aibotmanh.oauth_protocol.json_response', side_effect=switched):
            self.callback(pending['state'])
        self.assertEqual(self.read()['status'], 'disconnected')
        with connect(self.path) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM ai_oauth_tokens').fetchone()[0], 0)

    def test_refresh_is_serialized_and_reads_do_not_dispatch(self):
        self.connect_google()
        self.force_expiry()
        gate, release = threading.Event(), threading.Event()
        def refresh(*_args, **_kwargs):
            gate.set()
            self.assertTrue(release.wait(5))
            data = google_tokens(access_token=ACCESS + '-new')
            del data['refresh_token']
            return data
        with patch('aibotmanh.oauth_protocol.json_response', side_effect=refresh) as network:
            self.assertEqual(self.read()['status'], 'refresh_required')
            profile = self.client.get(f'/api/settings?project_id={self.project}', headers=self.headers).json()
            self.assertTrue(profile['provider']['configured'])
            network.assert_not_called()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(resolve_settings, self.path, self.project)
                try:
                    self.assertTrue(gate.wait(5))
                    with self.assertRaises(ConfigurationError):
                        resolve_settings(self.path, self.project)
                finally:
                    release.set()
                self.assertEqual(future.result().api_key, ACCESS + '-new')
            self.assertEqual(network.call_count, 1)
            self.assertEqual(parse_qs(network.call_args.kwargs['data'].decode())['refresh_token'], [REFRESH])
        self.assertEqual(resolve_settings(self.path,self.project).extra_credentials, (REFRESH,))

    def test_ambiguous_refresh_not_replayed_after_restart_or_disconnect(self):
        self.connect_google()
        self.force_expiry()
        with patch('aibotmanh.oauth_protocol.json_response', side_effect=ProviderError('fixture timeout','timeout')) as network:
            for _ in range(2):
                initialize(self.path)
                with self.assertRaises(ConfigurationError):
                    resolve_settings(self.path, self.project)
            self.assertEqual(network.call_count,1)
        self.connect_google()
        self.force_expiry()
        def disconnect(*_args, **_kwargs):
            save_selection(self.path,self.project,Selection(mode='disabled'))
            return google_tokens(access_token=ACCESS + '-rotated')
        with patch('aibotmanh.oauth_protocol.json_response',side_effect=disconnect):
            with self.assertRaises(ConfigurationError):
                resolve_settings(self.path,self.project)
        self.assertEqual(self.read()['status'],'disconnected')

    def test_ciphertext_cannot_be_moved_or_decrypted_with_another_key(self):
        self.connect_google()
        self.select(GOOGLE_MODE, self.other)
        with connect(self.path) as db:
            db.execute('INSERT INTO ai_oauth_tokens SELECT ?,mode,token_id,sealed,NULL FROM ai_oauth_tokens WHERE project_id=?',
                       (self.other,self.project))
        self.assertEqual(self.read(self.other)['status'], 'blocked')
        with patch.dict(os.environ, {'AIBOTMANH_OAUTH_VAULT_KEY':base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()}):
            self.assertEqual(self.read()['status'],'blocked')
            with self.assertRaises(ConfigurationError):
                resolve_settings(self.path,self.project)

    def test_chatgpt_issued_id_nonce_jwks_consent_and_revoke(self):
        self.select(OPENAI_MODE)
        _, args = self.start()
        self.assertEqual(args['client_id'], 'dynamic_agent_client')
        self.assertTrue(args['ext_agent_host_id'].startswith('urn:uuid:'))
        self.assertEqual(args['resource'], protocol.RESOURCE)
        issued = 'oaiapp_test_registration_fixture'
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
        jwk.update(kid='TEST-FIXTURE', use='sig')
        def tokens(nonce, scope=protocol.CHATGPT_SCOPES, subject='test-fixture-account'):
            identity = jwt.encode({'iss':protocol.ISSUER,'aud':issued,'sub':subject,
                                   'nonce':nonce,'iat':int(time.time()),'exp':int(time.time()) + 120}, key,
                                  algorithm='RS256',headers={'kid':'TEST-FIXTURE'})
            return google_tokens(scope=scope,id_token=identity)
        with patch('aibotmanh.oauth_protocol.json_response', return_value=tokens(args['nonce'],scope='openid')) as network:
            self.callback(args['state'], client_id=issued)
            self.assertEqual(network.call_count,1)
        self.assertEqual(self.read()['status'],'blocked')
        _, invalid = self.start()
        with patch('aibotmanh.oauth_protocol.json_response', side_effect=[tokens('wrong fixture nonce'), {'keys':[jwk]}]):
            self.callback(invalid['state'],client_id=issued)
        self.assertEqual(self.read()['status'],'blocked')
        _, pending = self.start()
        with patch('aibotmanh.oauth_protocol.json_response', side_effect=[tokens(pending['nonce']), {'keys':[jwk]}]) as network:
            self.callback(pending['state'],client_id=issued)
        form = parse_qs(network.call_args_list[0].kwargs['data'].decode())
        self.assertEqual(form['client_id'],[issued])
        self.assertEqual(form['resource'],[protocol.RESOURCE])
        self.assertEqual(self.read()['status'],'authorized_inference_blocked')
        _, returning = self.start()
        self.assertEqual(returning['client_id'], issued)
        self.assertEqual(returning['ext_agent_host_id'],args['ext_agent_host_id'])
        with patch('aibotmanh.oauth_protocol.json_response',side_effect=[tokens(returning['nonce'],subject='wrong-user-fixture'),{'keys':[jwk]}]):
            self.callback(returning['state'])
        self.assertEqual(self.read()['status'],'authorized_inference_blocked')
        self.force_expiry(protocol.CHATGPT)
        replacement = REFRESH + '-rotated'
        with patch('aibotmanh.oauth_protocol.json_response', return_value=google_tokens(
                scope=protocol.CHATGPT_SCOPES, refresh_token=replacement)) as refresh:
            result = self.client.post(f'/api/chat?project_id={self.project}', headers=self.headers,
                                      json={'message':'Blocked inference TEST FIXTURE'})
            self.assertEqual(result.status_code,503)
            self.assertIn('output-token cap',result.json()['detail'])
            refresh.assert_not_called()
            with patch('aibotmanh.ai_connections.json_response', return_value={'models':[{'slug':'text-fixture','visibility':'list'}]}):
                self.assertEqual(self.client.post(self.path_for('/check'),headers=self.headers).json()['status'],'metadata_verified')
            form = parse_qs(refresh.call_args.kwargs['data'].decode())
            self.assertEqual(form['refresh_token'],[REFRESH])
            self.assertEqual(form['resource'],[protocol.RESOURCE])
        with patch('aibotmanh.oauth_protocol.json_response',return_value={'issuer':protocol.ISSUER,'revocation_endpoint':protocol.ISSUER+'/api/accounts/oauth/revoke'}):
            @contextmanager
            def revoked(_url, _headers, *, data):
                self.assertEqual(parse_qs(data.decode())['token'],[replacement])
                yield type('Response',(),{'status':200})()
            with patch('aibotmanh.oauth_protocol.request',side_effect=revoked):
                self.assertEqual(self.client.delete(self.path_for(),headers=self.headers).json()['upstream_revocation'],'revoked')

    def test_vertex_router_chat_worker_text_agents_and_no_fallback(self):
        self.connect_google()
        reply = {'candidates':[{'finishReason':'STOP','content':{'parts':[{'thought':True,'text':'private thought fixture'},
                                                                          {'text':'VERTEX RESPONSE FIXTURE ONLY'}]}}],
                 'usageMetadata':{'promptTokenCount':3,'candidatesTokenCount':7,'thoughtsTokenCount':2,'totalTokenCount':12}}
        with patch('aibotmanh.oauth_providers.json_response',return_value=reply) as network:
            chat = self.client.post(f'/api/chat?project_id={self.project}',headers=self.headers,json={'message':'Fixture chat'})
            self.assertEqual(chat.status_code,200,chat.text)
            self.assertEqual(chat.json()['usage']['completion_tokens'],9)
            self.assertNotIn('private thought fixture',chat.text)
            for agent in ('research','seo','content','qa'):
                task = self.client.post('/api/tasks',headers=self.headers,
                                        json={'project_id':self.project,'agent':agent,'request':'Task fixture'}).json()['id']
                if agent == 'qa':
                    queued = self.client.post(f'/api/tasks/{task}/enqueue?project_id={self.project}',headers={**self.headers,'Idempotency-Key':'qa-oauth-fixture'},json={})
                    self.assertEqual(queued.status_code,202)
                    result = self.client.post(f'/api/worker/run-once?project_id={self.project}',headers=self.headers,json={})
                    self.assertEqual(result.json()['status'],'review',result.text)
                else:
                    result = self.client.post(f'/api/tasks/{task}/run?project_id={self.project}',headers=self.headers,json={})
                    self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(network.call_count,5)
            url, headers = network.call_args.args
            self.assertEqual(url,'https://aiplatform.googleapis.com/v1/projects/cloud-fixture-project/locations/global/publishers/google/models/gemini-fixture:generateContent')
            data = json.loads(network.call_args.kwargs['data'])
            self.assertEqual(data['generationConfig']['maxOutputTokens'],2000)
            self.assertIn('systemInstruction',data)
            self.assertEqual(headers['Authorization'],'Bearer '+ACCESS)
            with connect(self.path) as db:
                unavailable = [db.execute('INSERT INTO tasks(project_id,agent,request) VALUES(?,?,?)',
                               (self.project,agent,'TEST FIXTURE')).lastrowid
                               for agent in ('manager','design','learning','developer','system_auditor')]
            for task in unavailable:
                response = self.client.post(f'/api/tasks/{task}/run?project_id={self.project}',headers=self.headers,json={})
                self.assertEqual(response.status_code,503)
            self.select({'mode':'disabled'})
            response = self.client.post(f'/api/chat?project_id={self.project}',headers=self.headers,json={'message':'Fixture chat'})
            self.assertEqual(response.status_code,503)
            self.assertEqual(network.call_count,5)

    def test_disconnect_before_dispatch_and_rotated_secret_in_legacy_metadata(self):
        self.connect_google()
        def disconnection(_settings):
            save_selection(self.path,self.project,Selection(mode='disabled'))
            return provider
        with patch('aibotmanh.chat.create_provider',side_effect=disconnection) as factory:
            from unittest.mock import Mock
            provider = Mock()
            result = self.client.post(f'/api/chat?project_id={self.project}',headers=self.headers,json={'message':'Test fixture'})
            self.assertEqual(result.status_code,409,result.text)
            factory.assert_called_once()
            provider.generate.assert_not_called()
        matching = 'google-key-rotation-fixture-' + 'a'*32
        self.select({'mode':'gemini_key','model':matching})
        with patch.dict(os.environ,{'AIBOTMANH_GEMINI_API_KEY':matching}):
            self.assertNotIn(matching,json.dumps(self.read()))
            reply = self.client.post(f'/api/chat?project_id={self.project}',headers=self.headers,json={'message':matching})
            self.assertEqual(reply.status_code,422)

    def test_expired_oauth_credential_cannot_leak_as_model_metadata(self):
        self.connect_google()
        self.force_expiry()
        with connect(self.path) as db:
            db.execute('UPDATE ai_project_settings SET model=? WHERE project_id=?', (REFRESH,self.project))
        self.assertNotIn(REFRESH, json.dumps(self.read()))
        data = self.client.get(f'/api/settings?project_id={self.project}', headers=self.headers).json()
        self.assertNotIn(REFRESH,json.dumps(data))
        with patch.dict(os.environ, {'AIBOTMANH_GOOGLE_CLIENT_SECRET':os.environ['AIBOTMANH_OAUTH_VAULT_KEY']}):
            with self.assertRaises(ConfigurationError):
                protocol.google_client()


class OAuthContractTests(unittest.TestCase):
    def test_partial_upstream_http_is_a_sanitized_provider_error(self):
        with patch('aibotmanh.oauth_http.urllib.request.build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.side_effect = http.client.IncompleteRead(b'TEST FIXTURE upstream debug body')
            with self.assertRaises(ProviderError) as error:
                json_response('https://example.org/', {})
            self.assertEqual(error.exception.code,'invalid_response')
            self.assertNotIn('upstream debug body', str(error.exception))

    def test_sse_uses_official_payload_and_requires_terminal_completion(self):
        adapter = ChatGPTResponsesProvider(ModelSettings('chatgpt','https://api.openai.com/v1','fixture-text',ACCESS))
        message = {'type':'response.completed','response':{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':'STREAM TEST FIXTURE'}]}],
                                                           'usage':{'input_tokens':3,'output_tokens':4,'total_tokens':7}}}
        requests = []
        @contextmanager
        def stream(url, headers, *, data, timeout):
            requests.append((url,headers,json.loads(data)))
            yield io.BytesIO(('data: '+json.dumps(message)+'\n\n').encode())
        with patch('aibotmanh.oauth_providers.request',side_effect=stream):
            self.assertEqual(adapter.generate([{'role':'system','content':'Protocol test only'}, {'role':'user','content':'Fixture input'}]),'STREAM TEST FIXTURE')
            self.assertEqual(adapter.last_usage['completion_tokens'],4)
            del message['response']
            message['type'] = 'response.output_text.delta'
            with self.assertRaises(ProviderError):
                adapter.generate([{'role':'user','content':'Fixture input'}])
        endpoint, headers, payload = requests[0]
        self.assertEqual(endpoint,'https://api.openai.com/v1/responses')
        self.assertEqual(headers['Accept'],'text/event-stream')
        self.assertEqual(payload,{'model':'fixture-text','store':False,'stream':True,'instructions':'Protocol test only',
                                  'input':[{'role':'user','content':'Fixture input'}]})

    def test_metadata_requires_matching_shape_and_name(self):
        settings = ModelSettings('gemini','https://generativelanguage.googleapis.com/v1beta/openai','fixture-model',ACCESS)
        with patch('aibotmanh.ai_connections.json_response',return_value={'name':'models/fixture-model'}) as network:
            self.assertEqual(probe(settings)['status'],'error')
            network.return_value['supportedGenerationMethods'] = ['generateContent']
            self.assertEqual(probe(settings)['status'],'metadata_verified')

    def test_v9_and_original_v10_upgrade_idempotently_with_backup_integrity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'before.db'
            initialize(path)
            with connect(path) as db:
                db.execute("INSERT INTO memory(project_id,content) VALUES(1,'MIGRATION TEST FIXTURE ONLY')")
                for table in ('ai_oauth_attempts','ai_oauth_tokens','ai_oauth_host','ai_project_settings'):
                    db.execute('DROP TABLE ' + table)
                db.execute('PRAGMA user_version=9')
            v9 = Path(folder)/'restored-v9.db'
            backup(path,v9)
            initialize(v9)
            with connect(path) as db:
                db.execute('CREATE TABLE ai_project_settings(project_id INTEGER PRIMARY KEY REFERENCES projects(id),mode TEXT NOT NULL,model TEXT NOT NULL)')
                db.execute("INSERT INTO ai_project_settings VALUES(1,'openai_key','migration-fixture-model')")
                db.execute('PRAGMA user_version=10')
            v10 = Path(folder)/'restored-v10.db'
            backup(path,v10)
            for original in (v9,v10):
                initialize(original)
                initialize(original)
                with connect(original) as db:
                    self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], SCHEMA_VERSION)
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                    self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                    self.assertTrue(db.execute("SELECT 1 FROM memory WHERE content='MIGRATION TEST FIXTURE ONLY'").fetchone())
            self.assertEqual(read_selection(v10,1)['model'],'migration-fixture-model')
