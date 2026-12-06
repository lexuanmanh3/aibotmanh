"""Read authenticated GitHub Issues into pending business workflows."""

import hashlib
import json
import os
import re
from typing import Literal
from urllib.parse import urlencode

from fastapi import HTTPException
from pydantic import ValidationError

from aibotmanh import workflow
from aibotmanh.auth import owner_only
from aibotmanh.coding_contract import CONTROLLER_LABEL, REPOSITORY
from aibotmanh.oauth_http import request as github_request
from aibotmanh.providers import ProviderError
from aibotmanh.queue import DurableQueue, event, is_paused
from aibotmanh.schemas import Input, MAX_ID
from aibotmanh.sensitive import SECRET_NAMES, reject_secrets
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists


LABEL = 'aibotmanh-ready'
API = 'https://api.github.com/repos/' + REPOSITORY + '/issues'


class BridgeSettings(Input):
    mode: Literal['running', 'paused', 'stopped']


def _credentials():
    token = os.getenv('AIBOTMANH_BRIDGE_GITHUB_TOKEN', '')
    actor_id = os.getenv('AIBOTMANH_BRIDGE_AUTHOR_ID', '')
    if (not re.fullmatch(r'[A-Za-z0-9_]{16,512}', token)
            or not re.fullmatch(r'[1-9][0-9]{0,18}', actor_id)
            or int(actor_id) > MAX_ID
            or any(token == os.getenv(name) for name in SECRET_NAMES if name != 'AIBOTMANH_BRIDGE_GITHUB_TOKEN')):
        raise HTTPException(503, 'Cần credential GitHub Issues riêng và ID tác giả đã cho phép.')
    return token, int(actor_id)


def _github_issues(token):
    headers = {'Accept': 'application/vnd.github+json', 'Authorization': 'Bearer ' + token,
               'X-GitHub-Api-Version': '2026-03-10', 'User-Agent': 'AIBotManh-Local-Issue-Bridge'}
    items = []
    try:
        for page in range(1, 6):
            query = urlencode({'state': 'open', 'labels': LABEL, 'sort': 'created', 'direction': 'desc',
                               'per_page': 50, 'page': page})
            with github_request(API + '?' + query, headers, timeout=8) as response:
                raw = response.read(2000001)
            if len(raw) > 2000000:
                raise ValueError()
            batch = json.loads(raw)
            if not isinstance(batch, list) or len(batch) > 50:
                raise ValueError()
            items.extend(batch)
            if len(batch) < 50:
                return items
    except (ProviderError, ValueError, RecursionError):
        raise HTTPException(502, 'GitHub Issues không trả kết quả có thể xác minh.') from None
    raise HTTPException(409, 'Giảm số Issue mở mang nhãn nhận việc xuống dưới 250 trước khi đồng bộ.')


def _control(connection, project_id):
    project_exists(connection, project_id)
    row = connection.execute('SELECT mode,revision FROM issue_bridge_controls WHERE project_id=?',
                             (project_id,)).fetchone()
    return tuple(row) if row else ('stopped', 0)


def settings(path, principal, project_id, mode=None):
    owner_only(principal)
    with connect(path) as connection:
        if mode is not None:
            connection.execute('BEGIN IMMEDIATE')
        current, _ = _control(connection, project_id)
        if mode is not None:
            connection.execute('''INSERT INTO issue_bridge_controls(project_id,mode,revision) VALUES(?,?,1)
                ON CONFLICT(project_id) DO UPDATE SET mode=excluded.mode,revision=revision+1''', (project_id, mode))
            current = mode
        rows = connection.execute('''SELECT b.issue_number,b.task_id,b.created_at,t.status,
                (SELECT id FROM artifact_versions WHERE project_id=b.project_id AND task_id=b.task_id
                 ORDER BY version DESC LIMIT 1) artifact_version_id
            FROM issue_bridge_receipts b JOIN tasks t ON t.id=b.task_id AND t.project_id=b.project_id
            WHERE b.project_id=? ORDER BY b.created_at DESC,b.issue_number DESC LIMIT 100''', (project_id,))
        receipts = [{**dict(row), 'issue_url': f'https://github.com/{REPOSITORY}/issues/{row["issue_number"]}'}
                    for row in rows]
    try:
        _credentials()
        configured = True
    except HTTPException:
        configured = False
    return {'mode': current, 'credential_configured': configured, 'receipts': receipts}


def _issue_request(item, project_id, actor_id):
    if not isinstance(item, dict) or not isinstance(item.get('user'), dict):
        return None
    number, body, user = item.get('number'), item.get('body'), item['user']
    labels = item.get('labels')
    names = {label['name'].casefold() for label in labels if isinstance(label, dict) and
             isinstance(label.get('name'), str)} if isinstance(labels, list) else set()
    if (type(number) is not int or not 1 <= number <= MAX_ID or not isinstance(body, str) or len(body) > 8200
            or item.get('state') != 'open' or 'pull_request' in item or item.get('author_association') != 'OWNER'
            or item.get('url') != f'{API}/{number}' or user.get('type') != 'User'
            or type(user.get('id')) is not int or user['id'] != actor_id
            or CONTROLLER_LABEL in names or LABEL not in names):
        return None
    marker, _, instruction = body.partition('\n')
    if marker.rstrip('\r') != f'/aibotmanh project={project_id}':
        return None
    try:
        value = workflow.WorkflowRequest(request=instruction, project_id=project_id)
        value.request.encode("utf-8")
        reject_secrets(value.request)
    except (ValidationError, HTTPException, UnicodeError):
        return None
    return number, value


def poll(path, principal, project_id):
    owner_only(principal)
    with connect(path) as connection:
        fence = _control(connection, project_id)
        if fence[0] != 'running' or is_paused(connection, project_id):
            raise HTTPException(409, 'Bridge hoặc dự án đang dừng nhận Issue.')
    token, actor_id = _credentials()
    items = _github_issues(token)
    queue = DurableQueue(path)
    count = {'imported': 0, 'duplicates': 0, 'ignored': 0}
    with connect(path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        if _control(connection, project_id) != fence or is_paused(connection, project_id):
            raise HTTPException(409, 'Bridge hoặc dự án đã đổi trạng thái trong lúc đọc GitHub.')
        for item in items:
            candidate = _issue_request(item, project_id, actor_id)
            if not candidate:
                count['ignored'] += 1
                continue
            number, value = candidate
            existing = connection.execute('SELECT 1 FROM issue_bridge_receipts WHERE issue_number=?',
                                          (number,)).fetchone()
            issue_key = f'dev-controller:issue:{number}'
            if existing or connection.execute('SELECT 1 FROM coding_runs WHERE idempotency_key IN (?,?)',
                                              (issue_key, issue_key + ':local')).fetchone():
                count['duplicates'] += 1
                continue
            planned = workflow.create(connection, queue, principal, value, f'github-issue:{number}:intake', enqueue=False)
            if 'task_id' not in planned:
                count['ignored'] += 1
                continue
            task_id = planned['task_id']
            digest = hashlib.sha256(value.request.encode()).hexdigest()
            connection.execute('''INSERT INTO issue_bridge_receipts(issue_number,project_id,task_id,request_hash)
                VALUES(?,?,?,?)''', (number, project_id, task_id, digest))
            event(connection, task_id, 'github_issue_imported')
            count['imported'] += 1
    return count
