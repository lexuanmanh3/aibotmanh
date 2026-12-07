"""Bounded MCP Streamable HTTP client for an operator-approved local server."""

from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
import hashlib
import http.client
import json
import os
import re
import socket
from threading import Timer
import time

from fastapi import HTTPException

from aibotmanh.policy import require_tool, tool_permissions
from aibotmanh.queue import is_paused
from aibotmanh.sensitive import SECRET_NAMES, reject_context, reject_secrets
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists


PROTOCOL = '2025-11-25'
PERMISSION = 'mcp.read'
TIMEOUT = 8
MAX_RESPONSE = 128 * 1024
MAX_TOOLS = 80
TOOL_NAME = r'[A-Za-z0-9_.-]{1,128}'


@dataclass(frozen=True)
class Endpoint:
    port: int
    path: str
    tool: str
    schema_hash: str
    arguments: dict = field(repr=False)
    token: str = field(repr=False)
    timeout: int | None = None


def configuration(project_id):
    if os.getenv('AIBOTMANH_MCP_PROJECT_ID', '') != str(project_id):
        return None
    url = os.getenv('AIBOTMANH_MCP_URL', '')
    if not url:
        return None
    matched = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})(/[A-Za-z0-9_./-]{1,192})', url)
    if not matched or int(matched[1]) > 65535 or any(part in ('', '.', '..') for part in matched[2][1:].split('/')):
        raise HTTPException(503, 'Cấu hình MCP cần địa chỉ HTTP loopback và đường dẫn cố định.')
    tool = os.getenv('AIBOTMANH_MCP_READ_TOOL', '')
    schema_hash = os.getenv('AIBOTMANH_MCP_READ_SCHEMA_SHA256', '')
    token = os.getenv('AIBOTMANH_MCP_TOKEN', '')
    raw_args = os.getenv('AIBOTMANH_MCP_READ_ARGS', '{}')
    try:
        if tool and not re.fullmatch(TOOL_NAME, tool):
            raise ValueError
        if schema_hash and not re.fullmatch(r'[a-f0-9]{64}', schema_hash):
            raise ValueError
        if token and not re.fullmatch(r'[A-Za-z0-9_.~-]{24,512}', token):
            raise ValueError
        reject_secrets(token, configured=[os.getenv(name, '') for name in SECRET_NAMES if name != 'AIBOTMANH_MCP_TOKEN'])
        reject_secrets(tool + '\n' + raw_args)
        if len(raw_args.encode()) > 4096:
            raise ValueError
        arguments = json.loads(raw_args)
        if not isinstance(arguments, dict):
            raise ValueError
        json.dumps(arguments, ensure_ascii=False, allow_nan=False).encode('utf-8')
        reject_context(arguments)
    except (HTTPException, ValueError, RecursionError):
        raise HTTPException(503, 'Tên tool, tham số hoặc token trong cấu hình MCP chưa hợp lệ.') from None
    return Endpoint(int(matched[1]), matched[2], tool, schema_hash, arguments, token)


def status(connection, project_id, *, configure=configuration):
    endpoint = configure(project_id)
    return {
        'configured': endpoint is not None,
        'permission_enabled': tool_permissions(connection, project_id)[PERMISSION],
        'paused': is_paused(connection, project_id),
        'approved_tool': (endpoint.tool or None) if endpoint else None,
        'schema_pinned': bool(endpoint and endpoint.schema_hash),
    }


def protocol_error():
    return HTTPException(502, 'MCP server trả về phản hồi không tương thích.')


def json_message(payload):
    try:
        value = json.loads(payload.decode('utf-8'))
    except (UnicodeError, ValueError, RecursionError):
        raise protocol_error() from None
    if not isinstance(value, dict) or value.get('jsonrpc') != '2.0':
        raise protocol_error()
    return value


def sse_result(response, request_id):
    seen = 0
    data = []
    while line := response.readline(MAX_RESPONSE + 1 - seen):
        seen += len(line)
        if seen > MAX_RESPONSE:
            raise protocol_error()
        line = line.rstrip(b'\r\n')
        if line.startswith(b'data:'):
            value = line[5:]
            data.append(value[1:] if value.startswith(b' ') else value)
        if not line and data:
            payload = b'\n'.join(data)
            data.clear()
            if not payload:
                continue
            message = json_message(payload)
            if type(message.get('id')) is int and message['id'] == request_id:
                return message
    raise protocol_error()


def interrupt_socket(sock):
    with suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


class Client:
    def __init__(self, endpoint):
        self.endpoint = endpoint
        self.deadline = time.monotonic() + (endpoint.timeout or TIMEOUT)
        self.session_id = None
        self.next_id = 1
        self.initialized = False

    @contextmanager
    def request(self, method, payload):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise HTTPException(504, 'MCP server hết thời gian chờ.')
        connection = http.client.HTTPConnection('127.0.0.1', self.endpoint.port, timeout=remaining)
        headers = {'Accept': 'application/json, text/event-stream', 'Connection': 'close'}
        if self.endpoint.token:
            headers['Authorization'] = 'Bearer ' + self.endpoint.token
        if self.initialized:
            headers['MCP-Protocol-Version'] = PROTOCOL
        if self.session_id:
            headers['Mcp-Session-Id'] = self.session_id
        body = None
        if payload is not None:
            body = json.dumps(payload, allow_nan=False).encode()
            headers['Content-Type'] = 'application/json'
        timer = None
        try:
            connection.connect()
            timer = Timer(max(0, self.deadline - time.monotonic()), interrupt_socket, (connection.sock,))
            timer.daemon = True
            timer.start()
            connection.request(method, self.endpoint.path, body=body, headers=headers)
            with connection.getresponse() as response:
                yield response
        except (OSError, http.client.HTTPException):
            if time.monotonic() >= self.deadline:
                raise HTTPException(504, 'MCP server hết thời gian chờ.') from None
            raise HTTPException(502, 'Không nhận được phản hồi từ MCP server đã cấu hình.') from None
        except HTTPException as error:
            if error.status_code == 502 and time.monotonic() >= self.deadline:
                raise HTTPException(504, 'MCP server hết thời gian chờ.') from None
            raise
        finally:
            if timer:
                timer.cancel()
            connection.close()

    def rpc(self, method, params):
        request_id = self.next_id
        self.next_id += 1
        with self.request('POST', {'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params}) as reply:
            if reply.status in (401, 403):
                raise HTTPException(502, 'MCP server từ chối xác thực hoặc quyền.')
            if reply.status != 200:
                raise protocol_error()
            content_type = reply.getheader('Content-Type', '').split(';', 1)[0].strip().lower()
            if content_type == 'application/json':
                payload = reply.read(MAX_RESPONSE + 1)
                if len(payload) > MAX_RESPONSE:
                    raise protocol_error()
                message = json_message(payload)
            elif content_type == 'text/event-stream':
                message = sse_result(reply, request_id)
            else:
                raise protocol_error()
            if (type(message.get('id')) is not int or message['id'] != request_id
                    or 'error' in message or 'method' in message or not isinstance(message.get('result'), dict)):
                raise protocol_error()
            if method == 'initialize':
                session_id = reply.getheader('Mcp-Session-Id')
                if session_id is not None and not re.fullmatch(r'[!-~]{1,256}', session_id):
                    raise protocol_error()
                self.session_id = session_id
            return message['result']

    @contextmanager
    def open(self):
        result = self.rpc('initialize', {
            'protocolVersion': PROTOCOL, 'capabilities': {}, 'clientInfo': {'name': 'AIBotManh', 'version': '1.0'},
        })
        if result.get('protocolVersion') != PROTOCOL:
            raise HTTPException(502, 'MCP server chưa hỗ trợ giao thức đã ghim 2025-11-25.')
        self.initialized = True
        try:
            capabilities = result.get('capabilities')
            if not isinstance(capabilities, dict) or not isinstance(capabilities.get('tools'), dict):
                raise HTTPException(502, 'MCP server chưa cung cấp capability Tools.')
            with self.request('POST', {'jsonrpc': '2.0', 'method': 'notifications/initialized'}) as reply:
                if reply.status != 202:
                    raise protocol_error()
            yield self
        finally:
            if self.session_id and time.monotonic() < self.deadline:
                with suppress(HTTPException), self.request('DELETE', None):
                    pass  # Best-effort session teardown, including servers which reject DELETE.


def catalog(client):
    result = client.rpc('tools/list', {})
    rows = result.get('tools')
    if not isinstance(rows, list):
        raise protocol_error()
    tools = {}
    for row in rows[:MAX_TOOLS]:
        name = row.get('name') if isinstance(row, dict) else None
        if not isinstance(name, str) or not re.fullmatch(TOOL_NAME, name) or name in tools:
            raise protocol_error()
        try:
            reject_secrets(name, additional=(client.session_id or '',))
            if client.session_id and client.session_id in name:
                raise protocol_error()
        except HTTPException:
            raise protocol_error() from None
        hints = row.get('annotations')
        read_only = isinstance(hints, dict) and hints.get('readOnlyHint') is True and hints.get('destructiveHint') is not True
        schema = row.get('inputSchema')
        execution = row.get('execution', {})
        schema_hash = None
        if (isinstance(schema, dict) and schema.get('type') == 'object'
                and isinstance(execution, dict) and execution.get('taskSupport') in (None, 'forbidden', 'optional')):
            try:
                normalized = json.dumps(schema, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
            except (ValueError, RecursionError):
                raise protocol_error() from None
            schema_hash = hashlib.sha256(normalized).hexdigest()
        tools[name] = {'name': name, 'server_read_only_hint': read_only, 'schema_sha256': schema_hash}
    return tools, 'nextCursor' in result or len(rows) > MAX_TOOLS


def tool_text(result, session_id):
    blocks = result.get('content')
    if result.get('isError', False) is not False or not isinstance(blocks, list) or not 1 <= len(blocks) <= 8:
        raise HTTPException(502, 'MCP server báo lỗi hoặc trả kết quả ngoài phạm vi văn bản.')
    if any(not isinstance(block, dict) or block.get('type') != 'text' or not isinstance(block.get('text'), str)
           for block in blocks):
        raise HTTPException(502, 'MCP server trả kết quả ngoài phạm vi văn bản.')
    text = '\n'.join(block['text'] for block in blocks)
    if len(text.encode('utf-8', errors='replace')) > 16_000:
        raise protocol_error()
    try:
        reject_secrets(text, additional=(session_id or '',))
        if session_id and session_id in text:
            raise protocol_error()
        text.encode('utf-8')
    except (HTTPException, UnicodeError):
        raise HTTPException(502, 'Kết quả MCP bị chặn do chứa dữ liệu không phù hợp để hiển thị.') from None
    return text


def action(path, project_id, *, execute=False, configure=configuration):
    def gate():
        with connect(path, read_only=True) as connection:
            project_exists(connection, project_id)
            require_tool(connection, project_id, PERMISSION)
            if is_paused(connection, project_id):
                raise HTTPException(409, 'Dự án đang tạm dừng.')

    gate()
    endpoint = configure(project_id)
    if endpoint is None or (execute and not (endpoint.tool and endpoint.schema_hash)):
        raise HTTPException(409, 'Dự án chưa có cấu hình MCP hoặc schema của tool đọc đã được ghim.')
    with Client(endpoint).open() as client:
        tools, limited = catalog(client)
        candidate = tools.get(endpoint.tool)
        approved = bool(not limited and candidate and candidate['server_read_only_hint']
                        and candidate['schema_sha256'] == endpoint.schema_hash)
        if execute:
            if not approved:
                raise HTTPException(409, 'Danh mục MCP chưa xác nhận tool chỉ đọc với đúng schema đã ghim.')
            gate()
            result = client.rpc('tools/call', {'name': endpoint.tool, 'arguments': endpoint.arguments})
            output = {'tool': endpoint.tool, 'text': tool_text(result, client.session_id)}
        else:
            output = {'protocol': PROTOCOL, 'tools': list(tools.values()), 'limited': limited,
                      'approved_tool_available': approved}
    gate()
    return output
