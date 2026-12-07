"""Owner-selected, project-scoped read-only Google Sheets context."""

from collections import defaultdict
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import HTTPException
from pydantic import Field

from aibotmanh.oauth_http import json_response
from aibotmanh.providers import ProviderError
from aibotmanh.schemas import Input
from aibotmanh.sensitive import reject_context
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists

TOKEN_URL = 'https://oauth2.googleapis.com/token'
SHEETS_BASE = 'https://sheets.googleapis.com/v4/spreadsheets/'
READ_SCOPE = 'https://www.googleapis.com/auth/spreadsheets.readonly'
CREDENTIAL_FILE = 'AIBOTMANH_SHEETS_CREDENTIALS_FILE'
SOURCE_LIMIT = 24
CONTEXT_BYTES = 40000


class SheetSource(Input):
    label: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=600)
    cell_range: str = Field(min_length=1, max_length=28)


def _location(url):
    try:
        parsed = urlsplit(url)
        match = re.fullmatch(r'/spreadsheets/d/([A-Za-z0-9_-]{15,120})(?:/edit)?/?', parsed.path)
        gids = parse_qs(parsed.query, max_num_fields=16).get('gid', [])
        gids += parse_qs(parsed.fragment, max_num_fields=16).get('gid', [])
        if (parsed.scheme == 'https' and parsed.netloc == 'docs.google.com' and match
                and gids and len(set(gids)) == 1 and re.fullmatch(r'0|[1-9][0-9]{0,9}', gids[0])
                and int(gids[0]) <= 2**31 - 1):
            return match[1], int(gids[0])
    except ValueError:
        pass
    raise HTTPException(422, 'Dán liên kết Google Sheets của đúng tab, có gid trong URL.')


def _grid_range(gid, cell_range):
    match = re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6}):([A-Z]{1,3})([1-9][0-9]{0,6})', cell_range)
    if match:
        first, top, last, bottom = match.groups()
        columns = []
        for name in (first, last):
            value = 0
            for letter in name:
                value = value * 26 + ord(letter) - ord('A') + 1
            columns.append(value)
        if 1 <= int(bottom) - int(top) + 1 <= 100 and 1 <= columns[1] - columns[0] + 1 <= 40:
            return {'sheetId': gid, 'startRowIndex': int(top) - 1, 'endRowIndex': int(bottom),
                    'startColumnIndex': columns[0] - 1, 'endColumnIndex': columns[1]}
    raise HTTPException(422, 'Nhập vùng ô như A1:S40, tối đa 100 dòng và 40 cột mỗi nguồn.')


def _public(source):
    return {'id': source['id'], 'label': source['label'], 'cell_range': source['cell_range'],
            'url': f"https://docs.google.com/spreadsheets/d/{source['workbook']}/edit?gid={source['gid']}#gid={source['gid']}"}


def list_sources(path, project_id):
    with connect(path) as db:
        project_exists(db, project_id)
        rows = db.execute('SELECT * FROM google_sheet_sources WHERE project_id=? ORDER BY label,id', (project_id,))
        return {'credential_configured': bool(os.getenv(CREDENTIAL_FILE)), 'sources': [_public(row) for row in rows]}


def add_source(path, project_id, value):
    reject_context(value.model_dump())
    workbook, gid = _location(value.url)
    cell_range = value.cell_range.upper()
    _grid_range(gid, cell_range)
    source = {'id': secrets.token_hex(16), 'label': value.label, 'workbook': workbook, 'gid': gid, 'cell_range': cell_range}
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        project_exists(db, project_id)
        if db.execute('SELECT 1 FROM google_sheet_sources WHERE workbook=? AND project_id<>?', (workbook, project_id)).fetchone():
            raise HTTPException(409, 'Bảng này đã được gắn với dự án khác.')
        if db.execute('SELECT count(*) FROM google_sheet_sources WHERE project_id=?', (project_id,)).fetchone()[0] >= SOURCE_LIMIT:
            raise HTTPException(409, 'Dự án đã đạt giới hạn 24 nguồn Sheets.')
        created = db.execute('''INSERT INTO google_sheet_sources(id,project_id,label,workbook,gid,cell_range)
            VALUES(?,?,?,?,?,?) ON CONFLICT(project_id,workbook,gid,cell_range) DO NOTHING''',
            (source['id'], project_id, value.label, workbook, gid, cell_range)).rowcount
        if not created:
            raise HTTPException(409, 'Vùng ô này đã được kết nối với dự án.')
    return _public(source)


def remove_source(path, project_id, source_id):
    with connect(path) as db:
        if not db.execute('DELETE FROM google_sheet_sources WHERE project_id=? AND id=?',
                          (project_id, source_id)).rowcount:
            raise HTTPException(404, 'Không tìm thấy nguồn Sheets trong dự án.')
    return {'status': 'removed'}


def select_sources(db, project_id, source_ids):
    if len(source_ids) != len(set(source_ids)):
        raise HTTPException(422, 'Chọn mỗi nguồn Sheets một lần.')
    sources = []
    for source_id in source_ids:
        row = db.execute('SELECT * FROM google_sheet_sources WHERE project_id=? AND id=?', (project_id, source_id)).fetchone()
        if row is None:
            raise HTTPException(404, 'Không tìm thấy nguồn Sheets trong dự án.')
        sources.append(dict(row))
    return sources


def open_credential_file(path):
    if os.name != 'posix':
        return Path(path).open('rb')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        entry = os.fstat(fd)
        if not stat.S_ISREG(entry.st_mode) or entry.st_uid != os.getuid() or entry.st_mode & 0o077:
            raise PermissionError('Sheets credential must be a private, owner-owned file')
        return os.fdopen(fd, 'rb')
    except Exception:
        os.close(fd)
        raise


def _access_token():
    import jwt

    path = os.getenv(CREDENTIAL_FILE)
    if not path:
        raise HTTPException(503, 'Chưa cấu hình tài khoản Google Sheets chỉ đọc trên máy chủ.')
    try:
        with open_credential_file(path) as stream:
            data = stream.read(24001)
        if len(data) > 24000:
            raise ValueError()
        credential = json.loads(data)
        if (not isinstance(credential, dict) or credential.get('type') != 'service_account'
                or not re.fullmatch(r'[A-Za-z0-9._+-]{1,160}@[A-Za-z0-9.-]{1,160}\.gserviceaccount\.com',
                                    credential.get('client_email', ''))
                or not isinstance(credential.get('private_key'), str) or len(credential['private_key']) > 10000):
            raise ValueError()
        now = int(time.time())
        assertion = jwt.encode({'iss': credential['client_email'], 'scope': READ_SCOPE, 'aud': TOKEN_URL,
                                'iat': now, 'exp': now + 300}, credential['private_key'], algorithm='RS256')
    except (ValueError, TypeError, OSError, RecursionError, jwt.PyJWTError):
        raise HTTPException(503, 'Tài khoản Google Sheets trên máy chủ chưa hợp lệ.') from None
    try:
        response = json_response(TOKEN_URL, {'Content-Type': 'application/x-www-form-urlencoded'}, timeout=8, limit=16000,
                                 data=urlencode({'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer',
                                                 'assertion': assertion}).encode())
        token = response.get('access_token')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9._~+/-]{16,4096}={0,2}', token):
            raise ProviderError(code='invalid_response')
    except ProviderError:
        raise HTTPException(502, 'Google chưa cấp quyền đọc Sheets cho tài khoản kết nối.') from None
    return token


def _read_workbook(workbook, sources, token):
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
    filters = [{'gridRange': _grid_range(source['gid'], source['cell_range'])} for source in sources]
    payload = {'dataFilters': filters, 'valueRenderOption': 'FORMATTED_VALUE', 'majorDimension': 'ROWS'}
    try:
        response = json_response(SHEETS_BASE + workbook + '/values:batchGetByDataFilter', headers,
                                 data=json.dumps(payload).encode(), timeout=8, limit=250000)
    except ProviderError as error:
        advice = {'http_403': 'Kiểm tra quyền Người xem của tài khoản dịch vụ và Google Sheets API.',
                  'http_404': 'Kiểm tra bảng còn tồn tại và đã chia sẻ quyền Người xem.',
                  'http_400': 'Kiểm tra tab và vùng ô đã lưu có còn hợp lệ.',
                  'response_too_large': 'Vùng ô quá lớn. Hãy kết nối một vùng nhỏ hơn.'}
        raise HTTPException(502, 'Không đọc được Google Sheets. ' + advice.get(error.code, 'Thử lại sau.')) from None
    if response.get('spreadsheetId') != workbook or not isinstance(response.get('valueRanges'), list):
        raise HTTPException(502, 'Google Sheets trả về nguồn không khớp.')
    matches = response['valueRanges']
    result = {}
    for source, grid_filter in zip(sources, filters, strict=True):
        grid = grid_filter['gridRange']
        found = []
        for item in matches:
            returned = item.get('dataFilters') if isinstance(item, dict) else None
            if not isinstance(returned, list) or len(returned) != 1 or not isinstance(returned[0], dict):
                continue
            candidate = returned[0].get('gridRange')
            # Protobuf JSON can omit zero-valued indices. Other missing bounds remain mismatches.
            if isinstance(candidate, dict) and candidate == {k: v for k, v in grid.items() if v or k in candidate}:
                found.append(item)
        if len(found) != 1 or not isinstance(found[0].get('valueRange'), dict):
            raise HTTPException(502, 'Google Sheets trả về vùng ô không khớp. Kiểm tra vùng ô bị trùng hoặc không tồn tại.')
        value_range = found[0]['valueRange']
        rows = value_range.get('values', [])
        if (value_range.get('majorDimension', 'ROWS') != 'ROWS' or not isinstance(rows, list)
                or len(rows) > grid['endRowIndex'] - grid['startRowIndex'] or
                any(not isinstance(row, list) or len(row) > grid['endColumnIndex'] - grid['startColumnIndex']
                    or any(cell is not None and type(cell) not in (str, bool, int, float) for cell in row) for row in rows)):
            raise HTTPException(502, 'Google Sheets trả về dữ liệu ngoài vùng đã chọn.')
        data = [{'row': grid['startRowIndex'] + offset + 1, 'cells': row}
                for offset, row in enumerate(rows) if any(cell is not None and cell != '' for cell in row)]
        result[source['id']] = {**_public(source), 'read_at': int(time.time()), 'row_count': len(data), 'rows': data}
    return result


def read_context(sources):
    token = _access_token()
    by_workbook = defaultdict(list)
    for source in sources:
        by_workbook[source['workbook']].append(source)
    result = {}
    for workbook, group in by_workbook.items():
        result.update(_read_workbook(workbook, group, token))
    evidence = [result[source['id']] for source in sources]
    reject_context(evidence, additional=(token,))
    try:
        encoded = json.dumps(evidence, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, UnicodeError):
        raise HTTPException(502, 'Google Sheets trả về dữ liệu không hợp lệ.') from None
    if len(encoded) > CONTEXT_BYTES:
        raise HTTPException(422, 'Các vùng Sheets đã chọn vượt giới hạn dữ liệu. Chọn ít nguồn hơn hoặc thu nhỏ vùng ô.')
    return evidence


def preview(path, project_id, source_id):
    with connect(path) as db:
        sources = select_sources(db, project_id, [source_id])
    source = read_context(sources)[0]
    with connect(path) as db:
        select_sources(db, project_id, [source_id])
    return {**source, 'rows': source['rows'][:5]}
