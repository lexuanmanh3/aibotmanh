"""A real loopback HTTP transport with a constrained MCP protocol fixture."""

from contextlib import suppress
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.mcp import PROTOCOL


TOOL = 'read_project_summary'
SCHEMA = {'type': 'object', 'properties': {'project': {'type': 'string'}}, 'required': ['project']}
SCHEMA_HASH = hashlib.sha256(json.dumps(SCHEMA, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
OWNER = 'owner-only-mcp-fixture-credential'
TOKEN = 'mcp-server-fixture-only-credential'
SESSION = 'fixture-session-should-not-be-visible'


class MCPHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        server = self.server
        message = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        method = message['method']
        server.calls.append((self.path, method, message.get('params'), dict(self.headers)))
        if server.redirect:
            self.send_response(302)
            self.send_header('Location', '/not-approved')
            self.end_headers()
            return
        if method == 'notifications/initialized':
            self.send_response(202)
            self.end_headers()
            return
        if method == 'initialize':
            result = {'protocolVersion': PROTOCOL, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'fixture'}, 'instructions': TOKEN}
        elif method == 'tools/list':
            if server.on_list:
                server.on_list()
            result = {'tools': [{'name': TOOL, 'description': TOKEN, 'inputSchema': server.schema,
                                 'annotations': {'readOnlyHint': server.read_only}}]}
            if server.partial:
                result['nextCursor'] = 'fixture-next-page'
        else:
            result = {'content': [{'type': 'text', 'text': server.tool_text}], 'isError': server.tool_error}
        payload = json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': result}).encode()
        stream = server.sse and method in ('tools/list', 'tools/call')
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream' if stream else 'application/json; charset=utf-8')
        if method == 'initialize':
            self.send_header('Mcp-Session-Id', SESSION)
        self.end_headers()
        with suppress(OSError):
            if stream:
                self.wfile.write(b'id: start\r\ndata:\r\n\r\n: heartbeat\r\n\r\ndata: ' + payload + b'\r\n\r\n')
            else:
                self.wfile.write(payload)

    def do_DELETE(self):
        self.server.calls.append((self.path, 'DELETE', None, dict(self.headers)))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_args):
        pass


class MCPTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        server = self.enterContext(ThreadingHTTPServer(('127.0.0.1', 0), MCPHandler))
        self.server = server
        server.calls = []
        server.schema = SCHEMA
        server.read_only = True
        server.partial = False
        server.redirect = False
        server.sse = True
        server.on_list = None
        server.tool_error = False
        server.tool_text = 'Đã đọc báo cáo fixture VIMICRO.'
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        self.enterContext(patch.dict(os.environ, {
            'APP_TOKEN': OWNER, 'AIBOTMANH_MCP_PROJECT_ID': '1', 'AIBOTMANH_MCP_TOKEN': TOKEN,
            'AIBOTMANH_MCP_URL': f'http://127.0.0.1:{server.server_port}/mcp',
            'AIBOTMANH_MCP_READ_TOOL': TOOL, 'AIBOTMANH_MCP_READ_SCHEMA_SHA256': SCHEMA_HASH,
            'AIBOTMANH_MCP_READ_ARGS': '{"project":"VIMICRO-fixture"}',
        }))
        self.client = self.enterContext(TestClient(create_app(folder / 'mcp.db'),
                                                   headers={'Authorization': 'Bearer ' + OWNER}))

    def enable(self, allowed=True):
        return self.client.put('/api/projects/1/permissions', json={'tool': 'mcp.read', 'enabled': allowed})

    def post(self, path, project=1, **body):
        return self.client.post(f'/api/mcp/{path}?project_id={project}', json=body)

    def test_mcp_handshake_catalog_and_approved_call_over_real_http_and_sse(self):
        self.assertEqual(self.enable().status_code, 200)
        listed = self.post('catalog')
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertTrue(listed.json()['approved_tool_available'])
        self.assertEqual(listed.json()['tools'][0]['schema_sha256'], SCHEMA_HASH)
        self.assertNotIn(TOKEN, listed.text)
        self.assertNotIn(SESSION, listed.text)
        checked = self.post('check')
        self.assertEqual(checked.json(), {'tool': TOOL, 'text': self.server.tool_text})
        calls = self.server.calls
        self.assertEqual([call[1] for call in calls], [
            'initialize', 'notifications/initialized', 'tools/list', 'DELETE',
            'initialize', 'notifications/initialized', 'tools/list', 'tools/call', 'DELETE',
        ])
        self.assertEqual(calls[-2][2], {'name': TOOL, 'arguments': {'project': 'VIMICRO-fixture'}})
        self.assertEqual(calls[0][2]['capabilities'], {})
        for path, method, _, headers in calls:
            self.assertEqual(path, '/mcp')
            self.assertEqual(headers['Authorization'], 'Bearer ' + TOKEN)
            self.assertEqual(headers['Accept'], 'application/json, text/event-stream')
            if method != 'initialize':
                self.assertEqual(headers['MCP-Protocol-Version'], PROTOCOL)
                self.assertEqual(headers['Mcp-Session-Id'], SESSION)

    def test_mcp_refuses_unapproved_scope_and_caller_parameters_before_network(self):
        self.assertEqual(self.post('catalog').status_code, 403)
        self.enable()
        other = self.client.post('/api/projects', json={'name': 'MCP OTHER FIXTURE'}).json()['id']
        self.assertFalse(self.client.get(f'/api/mcp/settings?project_id={other}').json()['configured'])
        self.assertEqual(self.post('catalog', project=other).status_code, 403)
        self.assertEqual(self.post('check', name='other_tool').status_code, 422)
        reader = self.client.post('/api/projects/1/credentials', json={'label': 'Fixture', 'role': 'reader'}).json()['token']
        self.assertEqual(self.client.post('/api/mcp/catalog?project_id=1', json={},
                                          headers={'Authorization': 'Bearer ' + reader}).status_code, 403)
        with patch.dict(os.environ, {'AIBOTMANH_MCP_TOKEN': OWNER}):
            self.assertEqual(self.post('catalog').status_code, 503)
        with patch.dict(os.environ, {'AIBOTMANH_MCP_URL': 'http://localhost:9999/mcp'}):
            self.assertEqual(self.post('catalog').status_code, 503)
        self.assertEqual(self.server.calls, [])

    def test_mcp_does_not_call_partial_or_unpinned_catalog_or_after_revocation(self):
        self.enable()
        self.server.partial = True
        self.assertEqual(self.post('check').status_code, 409)
        self.server.partial = False
        self.server.schema = {'type': 'object'}
        self.assertEqual(self.post('check').status_code, 409)
        self.server.schema = SCHEMA
        self.server.read_only = False
        self.assertEqual(self.post('check').status_code, 409)
        self.server.read_only = True
        self.server.on_list = lambda: self.enable(False)
        self.assertEqual(self.post('check').status_code, 403)
        self.assertNotIn('tools/call', [call[1] for call in self.server.calls])

    def test_mcp_refuses_redirect_and_redacts_session_and_errors(self):
        self.enable()
        self.server.redirect = True
        self.assertEqual(self.post('catalog').status_code, 502)
        self.assertEqual([call[0] for call in self.server.calls], ['/mcp'])
        self.server.redirect = False
        self.server.tool_error = True
        self.server.tool_text = TOKEN
        response = self.post('check')
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(TOKEN, response.text)
        self.server.tool_error = False
        self.server.tool_text = SESSION
        response = self.post('check')
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(SESSION, response.text)

    def test_mcp_enforces_a_deadline_including_response_headers(self):
        self.enable()
        self.server.on_list = lambda: time.sleep(1.5)
        started = time.monotonic()
        with patch('aibotmanh.mcp.TIMEOUT', 0.75):
            self.assertEqual(self.post('catalog').status_code, 504)
        self.assertLess(time.monotonic() - started, 1.5)
