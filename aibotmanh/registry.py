"""Versioned code-reviewed capabilities. A role name never grants a tool."""

from dataclasses import dataclass
import re

from fastapi import HTTPException
from aibotmanh.sensitive import reject_secrets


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
    'developer': AgentDefinition('developer','Lập trình','github_workflow',max_output_tokens=0,
        capability_note='Owner coding qua GitHub runner riêng và Draft PR; cần credential/secret/model, không tự merge/deploy.'),
    'manager': AgentDefinition('manager', 'Điều phối', 'deterministic_router', capability_note='Giải phạm vi dự án và lập kế hoạch theo quy tắc; lưu kế hoạch trong hàng đợi.'),
    'content': AgentDefinition('content', 'Nội dung', 'text_draft', ('draft.generate','knowledge.read'), capability_note='Dùng model AI của dự án để viết bản nháp; luồng Agent yêu cầu nguồn đã xác nhận và QA.'),
    'research': AgentDefinition('research', 'Nghiên cứu', 'text_draft', ('draft.generate','knowledge.read'), capability_note='Luồng Agent tổng hợp trích đoạn từ public crawl đã lưu; lần crawl dùng chính sách riêng của owner.'),
    'seo': AgentDefinition('seo', 'SEO', 'text_draft', ('draft.generate','knowledge.read'), capability_note='Luồng Agent kiểm tra metadata của những trang đã crawl; chưa kết nối GSC/GA4/SERP.'),
    'qa': AgentDefinition('qa', 'Kiểm duyệt', 'text_draft', ('draft.generate','knowledge.read'), capability_note='Luồng Agent kiểm nguồn và phiên bản bản nháp trước khi owner duyệt nội bộ.'),
    'design': AgentDefinition('design', 'Thiết kế', 'unavailable', capability_note='Luồng Agent lưu brief ảnh; tạo ảnh cần image adapter.'),
    'learning': AgentDefinition('learning', 'Học từ phản hồi', 'unavailable', capability_note='Luồng Agent đánh giá đề xuất từ phản hồi và ca kiểm thử do owner chọn; không tự áp dụng vào Memory.'),
    'system_auditor': AgentDefinition('system_auditor', 'Kiểm tra hệ thống', 'deterministic_observer',
        input_schema='authorized_project_id', output_schema='system_check_report_v1', max_output_tokens=0,
        capability_note='Chạy theo yêu cầu owner tại Kiểm tra hệ thống; đọc snapshot DB, lưu báo cáo, không model/mạng/shell/tự sửa. Không phải pentest hoặc code review tự động.'),
}


WORKFLOW_MODES = {
    'manager': 'deterministic_plan',
    'research': 'saved_public_evidence',
    'seo': 'saved_page_analysis',
    'content': 'project_model',
    'design': 'brief_only',
    'qa': 'deterministic_version_review',
    'learning': 'owner_linked_candidate_evaluation',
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
    from aibotmanh.knowledge import retrieve
    project = dict(connection.execute('SELECT id,name,description FROM projects WHERE id=?', (project_id,)).fetchone())
    reject_secrets(project['description']+'\n'+task['request'])
    try:
        candidates=retrieve(connection,project_id,task['request'],limit=5)
    except HTTPException as error:
        if error.status_code!=403:
            raise
        candidates=[]
    knowledge,knowledge_bytes=[],0
    for item in candidates:
        size=len(item['excerpt'].encode())
        if knowledge_bytes+size<=budget_bytes:
            knowledge.append(item);knowledge_bytes+=size
    rows = connection.execute('SELECT id,content,created_at FROM memory WHERE project_id=? ORDER BY id DESC LIMIT 200', (project_id,)).fetchall()
    query = words(task['request'])
    ranked = sorted(rows, key=lambda row: (len(query & words(row['content'])), row['id']), reverse=True)
    selected, used, redacted = [], 0, 0
    for row in ranked:
        try:
            reject_secrets(row['content'])
        except HTTPException:
            redacted+=1
            continue
        size = len(row['content'].encode())
        if knowledge_bytes + used + size > budget_bytes:
            continue
        selected.append({**dict(row), 'provenance': 'manual_or_legacy_unverified'})
        used += size
        if len(selected) == 20:
            break
    return {'project': project, 'memory': selected, 'knowledge':knowledge,
            'context_limits': {'memory_candidates': len(rows), 'memory_bytes': used, 'knowledge_bytes':knowledge_bytes,
                               'memory_byte_limit': budget_bytes,'selected_text_bytes':used+knowledge_bytes,'redacted_memory_records':redacted}}
