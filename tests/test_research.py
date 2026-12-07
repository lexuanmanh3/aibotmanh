import json
import os
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from aibotmanh.api import create_app
from aibotmanh.crawler import CrawlError, PinnedHTTPS, PublicCrawler, Response, normalize_url, public_address, request_once, resolve_public
from aibotmanh.storage import connect


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'research.db'
        env={k:v for k,v in os.environ.items() if not k.startswith(('APP_TOKEN','LLM_','OPENAI_'))}
        env['APP_TOKEN']='research-test-only-'+'a'*32
        self.env=patch.dict(os.environ,env,clear=True);self.env.start();self.addCleanup(self.env.stop)
        self.client=TestClient(create_app(self.path));self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        self.client.headers['Authorization']='Bearer '+env['APP_TOKEN']
        self.settings='/api/research/settings?project_id=1'
        self.runs='/api/research/runs?project_id=1'
        self.no_sleep=patch('aibotmanh.crawler.time.sleep');self.no_sleep.start();self.addCleanup(self.no_sleep.stop)

    def configure(self,enabled=True):
        response=self.client.put(self.settings,json={'hosts':['example.org'],'enabled':enabled,'attestation':'OWNER TEST FIXTURE permits public crawl'})
        self.assertEqual(response.status_code,200,response.text)

    def test_url_network_policy_rejects_unsafe_variants_and_mixed_dns(self):
        for url in ['http://example.org/','https://example.org:444/','https://u:p@example.org/','https://example.org/?token=x','https://example.org/#x','https://example.org.evil.org/','https://127.0.0.1/','https://example.org/%0d%0aX','https://example.org/public/../private','https://example.org/%252fprivate']:
            with self.subTest(url=url),self.assertRaises(CrawlError):normalize_url(url,['example.org'])
        for address in ['127.0.0.1','10.0.0.1','169.254.169.254','::1','::2','::7f00:1','4000::1','8000::1','fec0::1','::ffff:8.8.8.8','64:ff9b::0808:0808','224.0.0.1']:
            self.assertFalse(public_address(address),address)
        records=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443)),(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1',443))]
        with patch('socket.getaddrinfo',return_value=records),self.assertRaises(CrawlError) as caught:resolve_public('example.org')
        self.assertEqual(caught.exception.code,'private_or_special_address_blocked')

    def test_socket_pins_validated_address_preserving_original_tls_hostname(self):
        address=(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))
        raw=Mock();raw.getpeername.return_value=('8.8.8.8',443)
        connection=PinnedHTTPS('example.org',address)
        with patch('socket.socket',return_value=raw),patch.object(connection._context,'wrap_socket') as wrap:
            connection.connect()
        raw.connect.assert_called_once_with(('8.8.8.8',443))
        wrap.assert_called_once_with(raw,server_hostname='example.org')

    def test_robots_redirect_and_content_guards_never_fetch_disallowed_targets(self):
        for robots,page,expected in [
            (b'User-agent: *\nDisallow: /private',Response(302,{'location':'/private'},b''),'robots_disallowed'),
            (b'User-agent: *\nDisallow: /priv*',Response(302,{'location':'/private'},b''),'robots_disallowed'),
            (b'User-agent: *\nAllow: /\nDisallow: /private',Response(302,{'location':'/private'},b''),'robots_disallowed'),
            (b'User-agent: *\nDisallow:',Response(302,{'location':'https://evil.org/'},b''),'url_not_allowed')]:
            seen=[]
            def transport(url):
                seen.append(url)
                return Response(200,{'content-type':'text/plain'},robots) if url.endswith('/robots.txt') else page
            with patch('aibotmanh.crawler.request_once',side_effect=transport),self.assertRaises(CrawlError) as caught:
                PublicCrawler(['example.org'],lambda:None).page('https://example.org/')
            self.assertEqual(caught.exception.code,expected)
            self.assertNotIn('https://example.org/private',seen)
            self.assertFalse(any('evil.org' in value for value in seen))

    def test_real_report_persists_fetched_provenance_and_never_auto_confirms_knowledge(self):
        self.configure()
        def transport(url):
            return Response(200,{'content-type':'text/plain'},b'User-agent: *\nDisallow:') if url.endswith('/robots.txt') else Response(200,{'content-type':'text/html; charset=utf-8'},b'<title>TEST FIXTURE ONLY</title><h1>Fixture</h1><script>DO NOT INCLUDE</script><p>Evidence test</p>')
        with patch('aibotmanh.crawler.request_once',side_effect=transport):response=self.client.post(self.runs,json={'urls':['https://example.org/']})
        self.assertEqual(response.status_code,200,response.text)
        report=response.json()['report'];page=report['pages'][0]
        self.assertEqual(page['source_status'],'fetched_public_https')
        self.assertEqual(page['verification'],'untrusted_fetched_not_owner_confirmed')
        self.assertNotIn('DO NOT INCLUDE',page['excerpt'])
        self.assertEqual(len(page['body_sha256']),64)
        self.assertTrue(all(metric['status']=='blocked' for metric in report['metrics'].values()))
        self.assertEqual(self.client.get('/api/knowledge?project_id=1').json(),[])
        self.assertEqual(self.client.get(self.runs).json()[0]['report'],report)
        self.assertEqual(self.client.post(self.runs,json={'urls':['https://example.org/']}).status_code,429)

    def test_missing_policy_scope_roles_pause_and_hourly_budget_fail_closed(self):
        self.assertEqual(self.client.post(self.runs,json={'urls':['https://example.org/']}).status_code,503)
        self.configure()
        self.client.post('/api/projects',json={'name':'OTHER RESEARCH TEST'})
        key=self.client.post('/api/projects/2/credentials',json={'label':'TEST','role':'editor'}).json()['token']
        headers={'Authorization':'Bearer '+key}
        self.assertEqual(self.client.get(self.runs,headers=headers).status_code,404)
        self.assertEqual(self.client.post('/api/research/runs?project_id=2',headers=headers,json={'urls':['https://example.org/']}).status_code,403)
        self.client.put('/api/projects/1/pause',json={'paused':True})
        self.assertEqual(self.client.post(self.runs,json={'urls':['https://example.org/']}).status_code,409)
        self.client.put('/api/projects/1/pause',json={'paused':False})
        with connect(self.path) as db:
            version=db.execute('SELECT version FROM research_settings WHERE project_id=1').fetchone()[0]
            db.execute("INSERT INTO research_runs VALUES('budget',1,?,'blocked',?,?,'{}')",(version,time.time()-40,time.time()-30))
            db.executemany("INSERT INTO research_requests(project_id,run_id,dispatched_at) VALUES(1,'budget',?)",[(time.time(),)]*40)
        with patch('aibotmanh.crawler.request_once') as transport:response=self.client.post(self.runs,json={'urls':['https://example.org/']})
        transport.assert_not_called()
        self.assertEqual(response.json()['report']['errors'][0]['code'],'hourly_request_budget_exhausted')

    def test_policy_change_midflight_discards_result_and_never_stores_source(self):
        self.configure()
        def transport(url):
            if url.endswith('/robots.txt'):return Response(404,{},b'')
            self.configure(False)
            return Response(200,{'content-type':'text/plain'},b'MUST NOT BE STORED TEST')
        with patch('aibotmanh.crawler.request_once',side_effect=transport):response=self.client.post(self.runs,json={'urls':['https://example.org/']})
        self.assertEqual(response.status_code,409)
        self.assertNotIn('MUST NOT BE STORED',self.client.get(self.runs).text)
        stored=self.client.get(self.runs).json()[0]
        self.assertEqual(stored['status'],'blocked')
        self.assertEqual(stored['report']['reason'],'completion_fenced_policy_or_lease_changed')

    def test_network_errors_sensitive_pages_and_robots_failures_are_explicit_not_success(self):
        self.configure()
        for mode in ('robots_unavailable','secret','timeout'):
            with connect(self.path) as db:db.execute('UPDATE research_runs SET started_at=?',(time.time()-40,))
            def transport(url):
                if mode=='timeout':raise CrawlError('network_or_protocol_error')
                if url.endswith('/robots.txt'):return Response(503,{},b'') if mode=='robots_unavailable' else Response(404,{},b'')
                return Response(200,{'content-type':'text/plain'},os.environ['APP_TOKEN'].encode())
            with patch('aibotmanh.crawler.request_once',side_effect=transport):response=self.client.post(self.runs,json={'urls':['https://example.org/']})
            self.assertEqual(response.json()['status'],'blocked')
            self.assertNotIn(os.environ['APP_TOKEN'],response.text)
            self.assertEqual(response.json()['report']['pages'],[])

    def test_transport_bounds_body_encoding_and_never_follows_redirect_implicitly(self):
        from aibotmanh.crawler import MAX_BYTES
        for headers in [[('content-encoding','gzip')],[('content-length',str(MAX_BYTES+1))]]:
            response=Mock();response.getheaders.return_value=headers
            transport=Mock();transport.getresponse.return_value=response
            with patch('aibotmanh.crawler.resolve_public',return_value=('validated',)),patch('aibotmanh.crawler.PinnedHTTPS',return_value=transport),self.assertRaises(CrawlError):request_once('https://example.org/')
            transport.close.assert_called_once()
            sent=transport.request.call_args.kwargs['headers']
            self.assertNotIn('Authorization',sent);self.assertNotIn('Cookie',sent)

    def test_malformed_meta_incomplete_http_and_encoded_secret_regressions(self):
        from aibotmanh.crawler import PageParser
        from fastapi import HTTPException
        parser=PageParser();parser.feed('<meta name=description content><meta name content=x>')
        self.assertEqual(parser.description,'')
        response=Mock();response.getheaders.return_value=[('content-length','20')]
        response.read1.side_effect=[b'short',b'']
        transport=Mock();transport.getresponse.return_value=response
        with patch('aibotmanh.crawler.resolve_public',return_value=('validated',)),patch('aibotmanh.crawler.PinnedHTTPS',return_value=transport),self.assertRaises(CrawlError) as caught:request_once('https://example.org/')
        self.assertEqual(caught.exception.code,'incomplete_response')
        encoded=''.join('%'+format(ord(c),'02x') for c in os.environ['APP_TOKEN'])
        with self.assertRaises(HTTPException):normalize_url('https://example.org/'+encoded,['example.org'])

    def test_lease_expiry_fences_late_source_and_commits_blocked_state(self):
        self.configure()
        def transport(url):
            if url.endswith('/robots.txt'):return Response(404,{},b'')
            with connect(self.path) as db:db.execute('UPDATE research_runs SET lease_until=?',(time.time()-1,))
            return Response(200,{'content-type':'text/plain'},b'LATE SOURCE TEST')
        with patch('aibotmanh.crawler.request_once',side_effect=transport):response=self.client.post(self.runs,json={'urls':['https://example.org/']})
        self.assertEqual(response.status_code,409)
        stored=self.client.get(self.runs).json()[0]
        self.assertEqual(stored['status'],'blocked')
        self.assertEqual(stored['report']['reason'],'completion_fenced_policy_or_lease_changed')
        self.assertNotIn('LATE SOURCE TEST',json.dumps(stored))

    def test_listing_expired_research_adds_reason_without_changing_storage(self):
        other = self.client.post('/api/projects', json={'name': 'OTHER RESEARCH PROJECT'}).json()['id']
        now = time.time()
        saved = {'pages': [{'title': 'stored evidence fixture'}]}
        terminal = {'reason': 'completion_fenced_policy_or_lease_changed'}
        rows = [
            ('expired', 1, 'running', now - 200, now - 20, json.dumps(saved)),
            ('active', 1, 'running', now - 5, now + 175, '{}'),
            ('completed', 1, 'completed', now - 400, now - 220, json.dumps(saved)),
            ('blocked', 1, 'blocked', now - 600, now - 420, json.dumps(terminal)),
            ('other-expired', other, 'running', now - 200, now - 20, '{}'),
        ]
        with connect(self.path) as db:
            db.executemany("INSERT INTO research_runs VALUES(?,?,'fixture-policy',?,?,?,?)", rows)
        with patch('aibotmanh.crawler.request_once') as transport:
            response = self.client.get(self.runs)
        transport.assert_not_called()
        self.assertEqual(response.status_code, 200)
        listed = {item['id']: (item['status'], item['report']) for item in response.json()}
        self.assertEqual(listed, {
            'expired': ('blocked', {**saved, 'reason': 'lease_expired_no_automatic_retry'}),
            'active': ('running', {}),
            'completed': ('completed', saved),
            'blocked': ('blocked', terminal),
        })
        with connect(self.path) as db:
            stored = {row['id']: (row['status'], row['report_json']) for row in db.execute(
                'SELECT id,status,report_json FROM research_runs')}
            self.assertEqual(stored, {run_id: (status, raw) for run_id, _, status, _, _, raw in rows})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM research_requests').fetchone()[0], 0)

    def test_robots_wildcards_anchors_encoded_path_and_literal_query_are_safe(self):
        robots=b'User-agent: *\nDisallow: /private*\nDisallow: /exact$\nDisallow: /*?add-to-cart=\nAllow: /private/public'
        def transport(url):
            return Response(200,{'content-type':'text/plain'},robots) if url.endswith('/robots.txt') else Response(200,{'content-type':'text/plain'},b'PUBLIC TEST FIXTURE')
        for path,blocked in [('/',False),('/private',True),('/private/public',True),('/%70rivate',True),('/exact',True),('/exact-more',False)]:
            with self.subTest(path=path),patch('aibotmanh.crawler.request_once',side_effect=transport):
                if blocked:
                    with self.assertRaises(CrawlError):PublicCrawler(['example.org'],lambda:None).page('https://example.org'+path)
                else:
                    self.assertEqual(PublicCrawler(['example.org'],lambda:None).page('https://example.org'+path)['http_status'],200)
        robots=b'User-agent: *\nDisallow: /pri*vate%24'
        with patch('aibotmanh.crawler.request_once',side_effect=transport),self.assertRaises(CrawlError):
            PublicCrawler(['example.org'],lambda:None).page('https://example.org/private%24/extra')
