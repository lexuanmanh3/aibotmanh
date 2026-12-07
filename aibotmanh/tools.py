"""Inventory over the existing project policy and a bounded native Knowledge check."""

import hashlib
import json
import re
import secrets
import time

from fastapi import HTTPException

from aibotmanh.knowledge import retrieve
from aibotmanh.policy import tool_permissions
from aibotmanh.queue import is_paused
from aibotmanh.registry import REGISTRY, definition
from aibotmanh.schemas import KNOWLEDGE_CHECK_LIMIT, KnowledgeToolCheck, KnowledgeToolReceipt
from aibotmanh.sensitive import reject_secrets


KNOWLEDGE_READ = 'knowledge.read'
VERSION = '1'
KNOWLEDGE_CONTRACT = {
    'version': VERSION,
    'input_schema': KnowledgeToolCheck.model_json_schema(),
    'output_schema': KnowledgeToolReceipt.model_json_schema(),
}
KNOWLEDGE_CONTRACT_SHA256 = hashlib.sha256(json.dumps(
    KNOWLEDGE_CONTRACT, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
METADATA = {
    'draft.generate': ('Tạo bản nháp', 'Nội dung', 'gọi model và tính ngân sách'),
    'draft.accept': ('Duyệt bản nháp', 'Phê duyệt', 'thay đổi trạng thái artifact'),
    'external.publish': ('Xuất bản ra ngoài', 'Xuất bản', 'ghi vào dịch vụ ngoài'),
    'knowledge.ingest': ('Thêm tài liệu', 'Knowledge', 'ghi tài liệu dự án'),
    KNOWLEDGE_READ: ('Tìm Knowledge đã xác nhận', 'Knowledge', 'đọc tài liệu của dự án'),
    'mcp.read': ('Đọc công cụ qua MCP', 'Kết nối', 'gọi server loopback dành riêng cho dự án'),
}


def catalog(connection, project_id):
    permissions = tool_permissions(connection, project_id)
    last = connection.execute('''SELECT id,agent_id,tool_version,checked_at,status,match_count
        FROM tool_checks WHERE project_id=? AND tool_id=? ORDER BY checked_at DESC,id DESC LIMIT 1''',
                              (project_id, KNOWLEDGE_READ)).fetchone()
    items = []
    for tool_id, allowed in permissions.items():
        name, category, impact = METADATA[tool_id]
        item = {
            'id': tool_id, 'name': name, 'category': category, 'impact': impact, 'source': 'aibotmanh',
            'implemented': tool_id != 'external.publish', 'permission_enabled': allowed,
            'agent_ids': [agent.id for agent in REGISTRY.values() if tool_id in agent.tools],
        }
        if tool_id == KNOWLEDGE_READ:
            item['check'] = {
                'version': VERSION, 'max_results': KNOWLEDGE_CHECK_LIMIT, 'last_result': dict(last) if last else None,
                'contract': {**KNOWLEDGE_CONTRACT, 'sha256': KNOWLEDGE_CONTRACT_SHA256},
            }
        items.append(item)
    return items


def checks(connection, project_id, limit):
    return [dict(row) for row in connection.execute('''SELECT id,tool_id,tool_version,agent_id,checked_at,status,match_count
        FROM tool_checks WHERE project_id=? ORDER BY checked_at DESC,id DESC LIMIT ?''', (project_id, limit))]


def check_knowledge(connection, project_id, value):
    agent = definition(value.agent_id)
    if KNOWLEDGE_READ not in agent.tools:
        raise HTTPException(403, 'Agent chưa có quyền dùng công cụ Knowledge.')
    query = value.query
    if not re.search(r'\w', query):
        raise HTTPException(422, 'Nhập từ khóa Knowledge để chạy kiểm tra.')
    reject_secrets(query)
    if is_paused(connection, project_id):
        raise HTTPException(409, 'Dự án đang tạm dừng.')
    count = len(retrieve(connection, project_id, query, limit=KNOWLEDGE_CHECK_LIMIT))
    receipt = dict(id=secrets.token_hex(16), tool_id=KNOWLEDGE_READ, tool_version=VERSION,
                   agent_id=agent.id, checked_at=time.time(), status='passed', match_count=count)
    connection.execute('''INSERT INTO tool_checks(id,project_id,tool_id,tool_version,agent_id,checked_at,status,match_count)
                          VALUES(?,?,?,?,?,?,?,?)''',
                       (receipt['id'], project_id, KNOWLEDGE_READ, VERSION, agent.id, receipt['checked_at'], 'passed', count))
    return receipt
