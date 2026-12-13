"""Manager's versioned business workflow inside the existing durable task queue."""

from dataclasses import asdict
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import secrets
import time
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import Field

from aibotmanh.agents import content, design, learning, manager, qa, research, seo
from aibotmanh.agents._inputs import ArtifactRef, json_text, read_artifact, reject_encoded_secrets
from aibotmanh.auth import Principal, authorize, owner_only
from aibotmanh.policy import save_artifact
from aibotmanh.queue import event, is_paused
from aibotmanh.schemas import Input, PositiveId
from aibotmanh import seo_skills
from aibotmanh.sensitive import reject_context, reject_secrets
from aibotmanh.storage import insertion_order


# This identity is confined to the stored, scoped plan and never exposed as a credential.
def worker_principal(project_id, *, learning_authorized=False):
    return Principal(owner=True) if learning_authorized else Principal(owner=False, project_id=project_id, role='editor')


ArtifactId = Annotated[str, Field(min_length=1, max_length=64)]


class LearningExample(Input):
    id: str = Field(min_length=1, max_length=128)
    applies: bool
    baseline: str = Field(min_length=1, max_length=4000)
    candidate: str = Field(min_length=1, max_length=4000)


class LearningInput(Input):
    task_id: PositiveId
    artifact_id: ArtifactId
    feedback_id: PositiveId
    rule: Literal['include_phrase', 'exclude_phrase']
    phrase: str = Field(min_length=1, max_length=200)
    examples: list[LearningExample] = Field(min_length=2, max_length=8)


class WorkflowRequest(Input):
    request: str = Field(min_length=1, max_length=8000)
    project_id: PositiveId | None = None
    qa_artifact_id: ArtifactId | None = None
    learning: LearningInput | None = None
    seo_audit_sha256: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')
    max_concurrency: Annotated[int, Field(strict=True, ge=1, le=4)] = 2


WORKFLOW_ROLES = frozenset({'research', 'seo', 'content', 'design', 'qa', 'learning'})


def ordered_steps(plan, project_id):
    """Validate the persisted single-project graph and return a stable execution order."""
    steps = plan.get('steps') if isinstance(plan, dict) else None
    if (not isinstance(steps, (list, tuple)) or not 1 <= len(steps) <= len(WORKFLOW_ROLES)
            or type(plan.get('project_id')) is not int or plan['project_id'] != project_id):
        raise HTTPException(409, 'Kế hoạch Agent không hợp lệ.')
    by_role = {}
    for step in steps:
        role = step.get('agent') if isinstance(step, dict) else None
        if not isinstance(role, str) or role not in WORKFLOW_ROLES or role in by_role:
            raise HTTPException(409, 'Kế hoạch Agent chứa vai trò không hợp lệ hoặc trùng lặp.')
        by_role[role] = step
    graph = {}
    for role, step in by_role.items():
        dependencies = step.get('depends_on')
        if (not isinstance(dependencies, (list, tuple)) or len(dependencies) >= len(by_role)
                or any(not isinstance(parent, str) or parent not in by_role for parent in dependencies)
                or len(set(dependencies)) != len(dependencies)):
            raise HTTPException(409, 'Kế hoạch Agent chứa bước phụ thuộc không hợp lệ.')
        graph[role] = dependencies
    if 'content' in graph and 'content' not in graph.get('qa', ()):
        raise HTTPException(409, 'Bản nháp Content cần bước QA độc lập.')
    try:
        return tuple(by_role[role] for role in TopologicalSorter(graph).static_order())
    except CycleError:
        raise HTTPException(409, 'Kế hoạch Agent chứa vòng phụ thuộc.') from None


def create(connection, queue, principal, value, key, *, enqueue=True):
    if not key or not 1 <= len(key) <= 128:
        raise HTTPException(422, 'Cần Idempotency-Key từ 1 đến 128 ký tự.')
    key = ('api:' if enqueue else 'bridge:') + key
    options = value.model_dump(exclude={'request', 'project_id', 'seo_audit_sha256'})
    # Keep v16 request fingerprints stable for the default execution policy.
    if options['max_concurrency'] == 2:
        options.pop('max_concurrency')
    if value.seo_audit_sha256 is not None:
        owner_only(principal)
        options['seo_audit_sha256'] = value.seo_audit_sha256
    reject_context((value.request, options, key))
    try:
        plan = manager.plan_request(connection, principal, value.request, value.project_id,
                                    review_existing=bool(value.qa_artifact_id))
        fingerprint = hashlib.sha256(json_text([value.request, options, enqueue]).encode()).hexdigest()
    except (ValueError, UnicodeError):
        raise HTTPException(422, 'Yêu cầu ngoài giới hạn văn bản.') from None
    public_plan = asdict(plan)
    if plan.status != 'planned':
        return public_plan
    project_id = plan.project_id
    authorize(principal, project_id, write=True)
    roles = {step['agent'] for step in ordered_steps(public_plan, project_id)}
    if value.seo_audit_sha256 is not None:
        if roles != {'seo'} or plan.blocked_actions or value.qa_artifact_id or value.learning:
            raise HTTPException(422, 'Lượt Skill này chỉ chạy kiểm tra SEO.')
    if value.learning is not None:
        owner_only(principal)
        if 'learning' not in roles:
            raise HTTPException(422, 'Bổ sung yêu cầu Learning trong kế hoạch.')
    existing = connection.execute('''SELECT w.task_id,w.request_hash,t.status FROM agent_workflows w
        JOIN tasks t ON t.id=w.task_id AND t.project_id=w.project_id
        WHERE w.project_id=? AND w.request_key=?''', (project_id, key)).fetchone()
    if existing:
        if existing['request_hash'] != fingerprint:
            raise HTTPException(409, 'Idempotency-Key đã gắn với yêu cầu khác.')
        return {**public_plan, 'task_id': existing['task_id'], 'task_status': existing['status'], 'deduplicated': True}
    if value.seo_audit_sha256 is not None and value.seo_audit_sha256 != seo_skills.AUDIT_SHA256:
        raise HTTPException(409, 'Phiên bản Skill đã đổi. Tải lại danh mục để chạy.')
    if is_paused(connection, project_id):
        raise HTTPException(409, 'Dự án đang tạm dừng.')
    if value.qa_artifact_id:
        _review_existing(connection, principal, project_id, value.qa_artifact_id)
    if value.learning:
        try:
            _learning_report(connection, principal, project_id, options['learning'])
        except ValueError:
            raise HTTPException(422, 'Cần liên kết phản hồi và ca đánh giá Learning hợp lệ.') from None
    agent = 'content' if 'content' in roles else plan.steps[0].agent
    task_id = connection.execute('INSERT INTO tasks(project_id,request,agent) VALUES(?,?,?) RETURNING id',
                                 (project_id, value.request, agent)).fetchone()[0]
    connection.execute('''INSERT INTO agent_workflows(task_id,project_id,request_key,request_hash,plan,options)
        VALUES(?,?,?,?,?,?)''', (task_id, project_id, key, fingerprint, json_text(public_plan), json_text(options)))
    event(connection, task_id, 'manager_plan_saved')
    if enqueue:
        queue.enqueue_in_transaction(connection, task_id, project_id, 'workflow:' + secrets.token_hex(16))
    return {**public_plan, 'task_id': task_id, 'task_status': 'queued' if enqueue else 'pending', 'deduplicated': False}


def get(connection, project_id, task_id):
    row = connection.execute('SELECT plan,options FROM agent_workflows WHERE task_id=? AND project_id=?',
                             (task_id, project_id)).fetchone()
    return (json.loads(row['plan']), json.loads(row['options'])) if row else None


def details(connection, project_id, task_id):
    workflow = get(connection, project_id, task_id)
    if not workflow:
        return None
    latest = connection.execute(f'''SELECT r.artifact_id,r.report,r.learning_decision,j.error_code
        FROM jobs j LEFT JOIN agent_workflow_results r ON j.id=r.job_id
        WHERE j.task_id=? AND j.project_id=? ORDER BY j.{insertion_order(connection)} DESC LIMIT 1''', (task_id, project_id)).fetchone()
    response = {'plan': workflow[0]}
    if workflow[1].get('seo_audit_sha256'):
        response['skill'] = 'seo-audit'
    if latest:
        response.update(artifact_version_id=latest['artifact_id'], results=json.loads(latest['report'] or '{}'),
                        learning_decision=json.loads(latest['learning_decision'] or 'null'),
                        job_error=latest['error_code'])
    response['steps'] = [dict(r) for r in connection.execute('''SELECT s.role,s.state,s.attempts
        FROM agent_workflow_steps s JOIN jobs j ON j.id=s.job_id
        WHERE s.project_id=? AND s.task_id=? AND j.id=(SELECT id FROM jobs
        WHERE project_id=? AND task_id=? ORDER BY ''' + insertion_order(connection) + ''' DESC LIMIT 1)
        ORDER BY s.role''', (project_id, task_id, project_id, task_id))]
    response['max_concurrency'] = workflow[1].get('max_concurrency', 2)
    return response


def checkpoint(connection, job, steps):
    reject_context(steps)
    saved = connection.execute('''INSERT INTO agent_workflow_results(job_id,report)
        SELECT id,? FROM jobs
        WHERE id=? AND project_id=? AND task_id=? AND status='running' AND attempt_token=? AND lease_until>?
        ON CONFLICT(job_id) DO UPDATE SET report=excluded.report''',
        (json_text(steps), job['id'], job['project_id'], job['task_id'], job['attempt_token'], time.time()))
    if saved.rowcount != 1:
        raise HTTPException(409, 'Lần chạy đã hết hiệu lực.')


def _read_content(connection, project_id, task_id, artifact_id):
    ref, value = read_artifact(connection, project_id, task_id, artifact_id)
    try:
        draft = json.loads(value)
        if (draft.pop('format') != 'content_draft_v1' or
                (draft['project_id'], draft['task_id'], draft['version']) != (project_id, task_id, ref.version)):
            raise ValueError()
        parts = tuple(content.DraftPart(part['kind'], part['text'],
                                        content.Citation(**part['citation']) if part['citation'] else None)
                      for part in draft.pop('parts'))
        parent = draft.pop('parent')
        decoded = content.Draft(**draft, parts=parts, parent=ArtifactRef(**parent) if parent else None)
        if decoded.content_hash != ref.content_hash:
            raise ValueError()
        return decoded
    except (AttributeError, ValueError, KeyError, TypeError, RecursionError):
        raise HTTPException(409, 'Phiên bản này thiếu bản nháp Content có cấu trúc.') from None


def _learning_inputs(connection, principal, project_id, options):
    fields = options.copy()
    examples = tuple(learning.Example(**value) for value in fields.pop('examples'))
    return learning.propose(connection, principal, project_id, **fields), examples


def _learning_report(connection, principal, project_id, options):
    proposal, examples = _learning_inputs(connection, principal, project_id, options)
    evaluation = learning.evaluate(principal, proposal, examples)
    return {'status': 'candidate' if evaluation.passed else 'blocked', 'proposal': asdict(proposal),
            'evaluation': asdict(evaluation), 'proposal_sha256': proposal.sha256,
            'evaluation_sha256': evaluation.sha256}


def _review_existing(connection, principal, project_id, artifact_id):
    row = connection.execute('SELECT task_id FROM artifact_versions WHERE id=? AND project_id=?',
                             (artifact_id, project_id)).fetchone()
    if not row:
        raise HTTPException(404, 'Không tìm thấy bản nháp trong dự án.')
    draft = _read_content(connection, project_id, row['task_id'], artifact_id)
    return qa.review_draft(connection, principal, draft, qa.Criteria())


def run_local_steps(connection, task, workflow, *, steps=None, draft=None, only_role=None):
    plan, options = workflow
    project_id, request = task['project_id'], task['request']
    principal = worker_principal(project_id)
    steps = {} if steps is None else steps
    roles = [step['agent'] for step in ordered_steps(plan, project_id)]
    if task['agent'] not in roles or ('content' in roles and task['agent'] != 'content'):
        raise HTTPException(409, 'Vai trò của tác vụ không khớp với kế hoạch Agent.')
    if only_role is not None:
        roles = [only_role]
    elif 'content' in roles:
        boundary = roles.index('content')
        roles = roles[:boundary] if draft is None else roles[boundary + 1:]
    for role in roles:
        if role == 'research':
            report = asdict(research.build_report(connection, principal, project_id, request[:4000]))
            for observation in report['observations']:
                observation['source'].pop('excerpt')
                observation['source'].pop('description')
            steps[role] = report
        elif role == 'seo':
            expected = options.get('seo_audit_sha256')
            if expected:
                steps[role] = seo_skills.audit(connection, principal, project_id, expected)
            else:
                report = asdict(seo.analyze(connection, principal, project_id))
                for page in report['pages']:
                    page.pop('excerpt')
                    page.pop('description')
                for finding in report['page_findings']:
                    finding['page'].pop('excerpt')
                    finding['page'].pop('description')
                steps[role] = report
        elif role == 'design':
            steps[role] = asdict(design.prepare_design(connection, principal, project_id, request[:4000]))
        elif role == 'qa':
            if draft is not None:
                steps[role] = asdict(qa.review_draft(connection, principal, draft, qa.Criteria()))
            elif options['qa_artifact_id']:
                try:
                    steps[role] = asdict(_review_existing(connection, principal, project_id, options['qa_artifact_id']))
                except (HTTPException, ValueError):
                    steps[role] = {'status': 'blocked', 'reason': 'qa_artifact_invalidated'}
            else:
                steps[role] = {'status': 'blocked', 'reason': 'qa_artifact_required'}
        elif role == 'learning':
            if steps.get('qa', {}).get('status') in ('needs_revision', 'blocked'):
                steps[role] = {'status': 'blocked', 'reason': 'qa_dependency_not_ready'}
            elif options['learning']:
                owner = worker_principal(project_id, learning_authorized=True)
                try:
                    steps[role] = _learning_report(connection, owner, project_id, options['learning'])
                except (HTTPException, ValueError):
                    steps[role] = {'status': 'blocked', 'reason': 'learning_inputs_invalidated'}
            else:
                steps[role] = {'status': 'blocked', 'reason': 'learning_inputs_required'}
    return steps


def draft_messages(connection, task, steps, settings):
    task_id, project_id = task['id'], task['project_id']
    graph = {s['agent']: s['depends_on'] for s in ordered_steps(get(connection, project_id, task_id)[0], project_id)}
    ancestors = set()
    def include(role):
        for parent in graph[role]:
            if parent not in ancestors:
                ancestors.add(parent)
                include(parent)
    include('content')
    steps = {role: report for role, report in steps.items() if role in ancestors}
    latest = connection.execute('SELECT action,feedback FROM task_reviews WHERE task_id=? ORDER BY id DESC LIMIT 1',
                                (task_id,)).fetchone()
    request = content.prepare_draft(connection, worker_principal(project_id), project_id, task_id,
                                    feedback=latest['feedback'] if latest and latest['action'] == 'revise' else '')
    messages = request.messages()
    # Crawl evidence accompanies the independently owner-confirmed Knowledge sources.
    # Pass only bounded summaries. Crawl metadata never constitutes a citation for Content.
    context = json.loads(messages[1]['content'])
    if 'research' in steps:
        observations = steps['research']['observations'][:5]
        context['unverified_public_crawl'] = [
            {'url': item['source']['url'], 'quote': item['quote']} for item in observations]
    if 'seo' in steps:
        context['seo_gap_summary'] = steps['seo']['metric_status']
    reject_context(context, additional=settings.credentials)
    if context['previous_draft']:
        reject_encoded_secrets(context['previous_draft'], additional=settings.credentials)
    messages[1]['content'] = json_text(context)
    return request, messages


def finalize(connection, queue, job, task, steps, draft=None):
    project_id, task_id = task['project_id'], task['id']
    if is_paused(connection, project_id):
        raise HTTPException(409, 'Dự án đang tạm dừng.')
    principal = worker_principal(project_id)
    if draft is not None:
        result = content.artifact_for_commit(connection, principal, draft)
        steps['content'] = {'status': 'review', 'draft_sha256': draft.content_hash}
        ready = steps.get('qa', {}).get('status') in (
            'needs_revision', 'needs_evidence_review', 'ready_for_owner_review')
        kind = 'draft'
    else:
        result = json_text({'format': 'agent_report_v1', 'steps': steps})
        ready = any(step['status'] in ('review', 'candidate', 'needs_evidence_review', 'ready_for_owner_review')
                    for step in steps.values())
        if 'content' in {s['agent'] for s in ordered_steps(get(connection, project_id, task_id)[0], project_id)}:
            ready = False
        kind = 'agent_report'
    reject_context(steps)
    reject_secrets(result)
    status = 'review' if ready else 'blocked'
    queue.complete(connection, job, None if ready else 'workflow_evidence_or_capability_missing')
    updated = connection.execute('''UPDATE tasks SET status=?,result=?,run_token=NULL
        WHERE id=? AND project_id=? AND status='running' AND run_token=?''',
                                 (status, result, task_id, project_id, job['attempt_token']))
    if updated.rowcount != 1:
        raise HTTPException(409, 'Lần chạy đã hết hiệu lực.')
    artifact_id = save_artifact(connection, task_id, project_id, result, kind)
    connection.execute('''INSERT INTO agent_workflow_results(job_id,artifact_id,report) VALUES(?,?,?)
        ON CONFLICT(job_id) DO UPDATE SET artifact_id=excluded.artifact_id,report=excluded.report''',
                       (job['id'], artifact_id, json_text(steps)))
    for role, step in steps.items():
        event(connection, task_id, 'agent_' + role + '_' + step['status'])
    event(connection, task_id, 'workflow_' + status)
    return {'status': status, 'artifact_version_id': artifact_id, 'result': result}


def check_approval(connection, project_id, task_id, review):
    workflow = details(connection, project_id, task_id)
    if not workflow or review.action == 'revise':
        return
    if review.approval_action != 'draft.accept' or review.destination != 'workspace':
        raise HTTPException(422, 'Kế hoạch này chỉ hỗ trợ duyệt nội bộ.')
    artifact_id = workflow.get('artifact_version_id')
    if not artifact_id or review.artifact_version_id != artifact_id:
        raise HTTPException(409, 'Hãy duyệt đúng phiên bản đã chạy qua QA.')
    read_artifact(connection, project_id, task_id, artifact_id)
    results = workflow['results']
    roles = {s['agent'] for s in ordered_steps(workflow['plan'], project_id)}
    if 'content' in roles and ('content' not in results or 'qa' not in results):
        raise HTTPException(409, 'Content cần checkpoint và QA đúng phiên bản trước khi duyệt.')
    principal = Principal(owner=True)
    options = get(connection, project_id, task_id)[1]
    if 'content' in results:
        draft = _read_content(connection, project_id, task_id, artifact_id)
        current = qa.review_draft(connection, principal, draft, qa.Criteria())
        if results.get('qa', {}).get('draft_sha256') != current.draft_sha256:
            raise HTTPException(409, 'Kết quả QA thuộc phiên bản khác.')
        _check_qa(current, review.feedback)
    elif options['qa_artifact_id'] and results.get('qa', {}).get('status') != 'blocked':
        _check_qa(_review_existing(connection, principal, project_id, options['qa_artifact_id']), review.feedback)
    if results.get('learning', {}).get('status') == 'candidate':
        proposal, examples = _learning_inputs(connection, principal, project_id, options['learning'])
        try:
            decision = learning.owner_decide(connection, principal, proposal, examples,
                proposal_sha256=results['learning']['proposal_sha256'], evaluation_sha256=results['learning']['evaluation_sha256'],
                approve=True, attestation=review.feedback)
        except ValueError:
            raise HTTPException(422, 'Cần xác nhận của owner cho đề xuất Learning.') from None
        connection.execute('UPDATE agent_workflow_results SET learning_decision=? WHERE artifact_id=?',
                           (json_text(asdict(decision)), artifact_id))


def _check_qa(result, feedback):
    if result.status == 'needs_revision':
        raise HTTPException(409, 'QA yêu cầu sửa bản nháp trước khi duyệt.')
    if result.status == 'needs_evidence_review' and not feedback:
        raise HTTPException(422, 'Owner cần ghi xác nhận đã kiểm tra nguồn của các claim.')
