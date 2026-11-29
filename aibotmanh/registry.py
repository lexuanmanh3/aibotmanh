"""Versioned code-reviewed capabilities. A role name never grants a tool."""

from dataclasses import dataclass
import re

from fastapi import HTTPException


@dataclass(frozen=True)
class AgentDefinition:
    id: str
    label: str
    execution_mode: str
    tools: tuple[str, ...] = ()
    version: str = '1'
    max_output_tokens: int = 2000
    skills: tuple[str, ...] = ()
    input_schema: str = 'project_context_v1'
    output_schema: str = 'text_draft_v1'
    capability_note: str = ''


REGISTRY = {
    'manager': AgentDefinition('manager', 'Điều phối', 'deterministic_router', capability_note='Giải project/ambiguity và tạo task; chưa LLM DAG planner.'),
    'content': AgentDefinition('content', 'Nội dung', 'text_draft', ('draft.generate',), capability_note='Tạo bản nháp, cần người dùng kiểm chứng claim.'),
    'research': AgentDefinition('research', 'Nghiên cứu', 'text_draft', ('draft.generate',), capability_note='Chỉ bản nháp/kế hoạch nghiên cứu; chưa web search/crawl.'),
    'seo': AgentDefinition('seo', 'SEO', 'text_draft', ('draft.generate',), capability_note='Chỉ bản nháp; chưa có số liệu GSC/GA4/SERP.'),
    'qa': AgentDefinition('qa', 'Kiểm duyệt', 'text_draft', ('draft.generate',), capability_note='Đề xuất kiểm tra bằng text; chưa QA độc lập cho publish.'),
    'design': AgentDefinition('design', 'Thiết kế', 'unavailable', capability_note='Chưa cấu hình/triển khai image adapter.'),
    'learning': AgentDefinition('learning', 'Học từ phản hồi', 'unavailable', capability_note='Chưa có candidate/evaluation pipeline.'),
}


def definition(agent_id):
    if agent_id not in REGISTRY:
        raise HTTPException(422, 'Unknown agent')
    return REGISTRY[agent_id]


def require_text_agent(agent_id):
    agent = definition(agent_id)
    if agent.execution_mode != 'text_draft':
        raise HTTPException(503, 'Agent capability is not implemented/configured')
    return agent


def words(text):
    return set(re.findall(r'\w{2,}', text.casefold()))


def build_context(connection, project_id, task, budget_bytes=16000):
    project = dict(connection.execute('SELECT id,name,description FROM projects WHERE id=?', (project_id,)).fetchone())
    rows = connection.execute('SELECT id,content,created_at FROM memory WHERE project_id=? ORDER BY id DESC LIMIT 200', (project_id,)).fetchall()
    query = words(task['request'])
    ranked = sorted(rows, key=lambda row: (len(query & words(row['content'])), row['id']), reverse=True)
    selected, used = [], 0
    for row in ranked:
        size = len(row['content'].encode())
        if used + size > budget_bytes:
            continue
        selected.append({**dict(row), 'provenance': 'manual_or_legacy_unverified'})
        used += size
        if len(selected) == 20:
            break
    return {'project': project, 'memory': selected,
            'context_limits': {'memory_candidates': len(rows), 'memory_bytes': used, 'memory_byte_limit': budget_bytes}}
