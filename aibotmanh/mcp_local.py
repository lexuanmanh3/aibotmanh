"""A loopback MCP connector for one owner-selected Google Sheets range."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
from typing import Annotated

from fastapi import HTTPException, Path, Request
from fastapi.responses import JSONResponse, Response

from aibotmanh import google_sheets, mcp
from aibotmanh.policy import require_tool
from aibotmanh.queue import is_paused
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists


NAME = 'google_sheets_read'
ROUTE = '/mcp/google-sheets'
SOURCE_ENV = 'AIBOTMANH_MCP_SHEETS_SOURCE'
SCHEMA = {'type': 'object', 'properties': {}, 'additionalProperties': False}
SCHEMA_HASH = hashlib.sha256(json.dumps(SCHEMA, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
TOOL = {'name': NAME, 'description': 'Đọc bản xem trước vùng Google Sheets được duyệt cho dự án.',
        'inputSchema': SCHEMA, 'annotations': {'readOnlyHint': True, 'destructiveHint': False}}


def source_profile(value):
    match = re.fullmatch(r'([1-9][0-9]{0,18}):([a-f0-9]{32})', value)
    if match and int(match[1]) <= 2**63 - 1:
        return int(match[1]), match[2]
    return None


def require_source(database, project_id, source_id):
    with connect(database, read_only=True) as db:
        project_exists(db, project_id)
        require_tool(db, project_id, mcp.PERMISSION)
        if is_paused(db, project_id):
            raise HTTPException(409, 'Dự án đang tạm dừng.')
        google_sheets.select_sources(db, project_id, [source_id])


def project_result(database, project_id, source_id, *, read=False):
    require_source(database, project_id, source_id)
    if read:
        source = google_sheets.preview(database, project_id, source_id)
        require_source(database, project_id, source_id)
        rows = list(source['rows'])
        while True:
            text = json.dumps({'label': source['label'], 'cell_range': source['cell_range'],
                               'read_at': source['read_at'], 'row_count': source['row_count'],
                               'truncated': source['row_count'] > len(rows), 'rows': rows},
                              ensure_ascii=False, allow_nan=False)
            if len(text.encode()) <= 14_000:
                return {'content': [{'type': 'text', 'text': text}], 'isError': False}
            rows.pop()
    return {'tools': [TOOL]}


def mount(app, database, port):
    # Use ephemeral per-process, per-project credentials distinct from the dashboard owner token.
    key = secrets.token_bytes(32)
    host = f'127.0.0.1:{port}'
    sheet = source_profile(os.getenv(SOURCE_ENV, '')) if os.getenv(google_sheets.CREDENTIAL_FILE) else None

    def token(project_id):
        return hmac.new(key, str(project_id).encode(), 'sha256').hexdigest()

    def configuration(project_id):
        external = mcp.configuration(project_id)
        if external is not None or not sheet or sheet[0] != project_id:
            return external
        # Separate OAuth and Sheets read waits are each bounded by the existing adapter.
        return mcp.Endpoint(port, f'{ROUTE}/{project_id}', NAME, SCHEMA_HASH, {}, token(project_id), timeout=20)

    @app.post(f'{ROUTE}/{{project_id}}', include_in_schema=False)
    async def tool_request(request: Request, project_id: Annotated[int, Path(gt=0, le=2**63 - 1)]):
        headers = request.headers
        if (not request.client or request.client.host != '127.0.0.1'
                or headers.getlist('host') != [host]
                or headers.getlist('origin') not in ([], [f'http://{host}'])):
            raise HTTPException(403, 'Kết nối MCP nội bộ bị từ chối.')
        auth = headers.getlist('authorization')
        if len(auth) != 1 or not secrets.compare_digest(auth[0].encode(), ('Bearer ' + token(project_id)).encode()):
            raise HTTPException(401, 'MCP cần thông tin xác thực riêng của dự án.')
        if not sheet or sheet[0] != project_id:
            raise HTTPException(404, 'Dự án chưa có vùng Google Sheets cho MCP.')
        if headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
            raise HTTPException(415)
        accepted = {item.split(';', 1)[0].strip().lower() for item in headers.get('accept', '').split(',')}
        if not {'application/json', 'text/event-stream'} <= accepted:
            raise HTTPException(406)
        body = await request.body()
        if len(body) > 4096:
            raise HTTPException(413)
        try:
            message = json.loads(body.decode('utf-8'))
        except (UnicodeError, ValueError, RecursionError):
            raise HTTPException(400, 'JSON-RPC MCP chưa hợp lệ.') from None
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0':
            raise HTTPException(400, 'JSON-RPC MCP chưa hợp lệ.')
        method, params = message.get('method'), message.get('params', {})
        if method != 'initialize' and headers.getlist('mcp-protocol-version') != [mcp.PROTOCOL]:
            raise HTTPException(400, 'Phiên bản MCP chưa hợp lệ.')
        if method == 'notifications/initialized' and 'id' not in message and params == {}:
            return Response(status_code=202)
        if type(message.get('id')) is not int:
            raise HTTPException(400, 'JSON-RPC MCP cần ID hợp lệ.')
        if method == 'initialize' and isinstance(params, dict) and params.get('protocolVersion') == mcp.PROTOCOL:
            result = {'protocolVersion': mcp.PROTOCOL, 'capabilities': {'tools': {}},
                      'serverInfo': {'name': 'AIBotManh Google Sheets', 'version': '1.0'}}
        elif method == 'tools/list' and params == {}:
            result = await asyncio.to_thread(project_result, database, project_id, sheet[1])
        elif method == 'tools/call' and params == {'name': NAME, 'arguments': {}}:
            result = await asyncio.to_thread(project_result, database, project_id, sheet[1], read=True)
        else:
            return JSONResponse({'jsonrpc': '2.0', 'id': message['id'],
                                 'error': {'code': -32602, 'message': 'Phương thức hoặc tham số MCP chưa được hỗ trợ.'}})
        return JSONResponse({'jsonrpc': '2.0', 'id': message['id'], 'result': result},
                            headers={'Cache-Control': 'no-store'})

    return configuration
