"""Deterministic project resolution. Ambiguity never silently creates a task."""

import re

from fastapi import HTTPException

from aibotmanh.auth import authorize


def resolve(connection, principal, request, project_id=None):
    if project_id is not None:
        authorize(principal, project_id, write=True)
        row = connection.execute('SELECT id,name FROM projects WHERE id=?', (project_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Project not found')
        return {'status': 'resolved', 'project_id': row['id'], 'project_name': row['name'], 'method': 'explicit_context'}
    projects = connection.execute('SELECT id,name FROM projects ORDER BY id').fetchall() if principal.owner else connection.execute('SELECT id,name FROM projects WHERE id=?', (principal.project_id,)).fetchall()
    matches = [row for row in projects if re.search(r'(?<!\w)' + re.escape(row['name']) + r'(?!\w)', request, flags=re.IGNORECASE)]
    selected = matches[0] if len(matches) == 1 else projects[0] if len(projects) == 1 and not matches else None
    if selected:
        authorize(principal, selected['id'], write=True)
        return {'status': 'resolved', 'project_id': selected['id'], 'project_name': selected['name'], 'method': 'name_match' if matches else 'only_authorized_project'}
    return {'status': 'needs_clarification', 'message': 'Vui lòng chọn dự án cho yêu cầu này.',
            'candidates': [dict(row) for row in (matches or projects)]}
