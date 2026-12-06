"""Read the official checklist as data for a bounded coding campaign."""

import base64
import binascii
from collections import Counter
import re

from aibotmanh.dev_control_state import ControlError, digest


CHECKLIST = 'docs/MASTER_TASKS.md'
MAX_ISSUES = 3
MAX_PAGES = 4
TASK_ID = r'[A-Z]{1,3}[0-9]{2}[a-z]?'
CHECKBOX = re.compile(r'^\s*- \[([ xX])\]\s+(.*)$')


def read_checklist(read, sha):
    value = read(f'/contents/{CHECKLIST}?ref={sha}')
    if value.get('type') != 'file' or value.get('path') != CHECKLIST or value.get('encoding') != 'base64':
        raise ControlError('Không xác minh được tệp MASTER_TASKS trên GitHub.')
    try:
        content = base64.b64decode(''.join(value['content'].split()), validate=True).decode('utf-8')
    except (KeyError, TypeError, ValueError, AttributeError, binascii.Error):
        raise ControlError('Không đọc được MASTER_TASKS trên GitHub.') from None
    rows = []
    entry = None
    for line in content.splitlines():
        if match := CHECKBOX.fullmatch(line):
            if entry:
                rows.append(entry)
            mark, description = match.groups()
            task = re.match(r'(' + TASK_ID + r')(?:\s+|(?=\s*[—–:]))', description)
            entry = (task[1] if task else None, mark != ' ', [description])
        elif entry and line.startswith('  ') and line.strip():
            entry[2].append(line.strip())
        elif entry and line.strip():
            rows.append(entry)
            entry = None
    if entry:
        rows.append(entry)
    if not rows:
        raise ControlError('MASTER_TASKS chưa có tiêu chí dạng checklist.')
    return [(task, checked, digest(lines)) for task, checked, lines in rows]


def available_tasks(checklist):
    counts = Counter(code for code, _, _ in checklist if code)
    return {code: version for code, checked, version in checklist if code and not checked and counts[code] == 1}


def dependencies_done(checklist, dependencies):
    return all([checked for code, checked, _ in checklist if code == dependency] == [True]
               for dependency in dependencies)
