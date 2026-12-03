"""Validation and bindings used by the capability modules."""

from dataclasses import dataclass
import hashlib
import json
import re

from fastapi import HTTPException

from aibotmanh.auth import authorize
from aibotmanh.sensitive import reject_secrets, safe_url
from aibotmanh.tasks import find_task, project_exists


def clean(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('Văn bản trống hoặc vượt giới hạn.')
    value.encode('utf-8')
    reject_secrets(value)
    return value.strip()


def json_text(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


def reject_encoded_secrets(value, *, additional=()):
    reject_secrets(value, additional=additional)
    if value.lstrip()[:1] not in ('{', '[', '"'):
        return
    try:
        pending = [json.loads(value)]
    except json.JSONDecodeError:
        return
    except RecursionError:
        raise ValueError('Dữ liệu JSON lồng quá sâu.') from None
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            reject_secrets(item, additional=additional)
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())


def sha256(value):
    return hashlib.sha256(value.encode()).hexdigest()


def check_sha256(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        raise ValueError('Cần mã SHA-256 hợp lệ.')


def source_url(value):
    value = clean(value, 2048)
    safe_url(value)
    return value


def scoped_project(connection, principal, project_id, *, write=False):
    authorize(principal, project_id, write=write)
    project_exists(connection, project_id)


def scoped_task(connection, principal, project_id, task_id, *, write=False):
    authorize(principal, project_id, write=write)
    return dict(find_task(connection, task_id, project_id))


@dataclass(frozen=True)
class ArtifactRef:
    id: str
    version: int
    content_hash: str
    created_at: str


def read_artifact(connection, project_id, task_id, artifact_id=None):
    # Internal helper. Call a scoped task guard before reading versions.
    if artifact_id is None:
        row = connection.execute('''SELECT id, version, content, content_hash, created_at FROM artifact_versions
            WHERE project_id=? AND task_id=? ORDER BY version DESC LIMIT 1''', (project_id, task_id)).fetchone()
        if row is None:
            return None, ''
    else:
        row = connection.execute('''SELECT id, version, content, content_hash, created_at FROM artifact_versions
            WHERE project_id=? AND task_id=? AND id=?''', (project_id, task_id, artifact_id)).fetchone()
        if row is None:
            raise HTTPException(404, 'Không tìm thấy phiên bản trong nhiệm vụ.')
    if sha256(row['content']) != row['content_hash']:
        raise HTTPException(409, 'Phiên bản lưu trữ không khớp mã băm.')
    reject_encoded_secrets(row['content'])
    return ArtifactRef(row['id'], row['version'], row['content_hash'], row['created_at']), row['content']
