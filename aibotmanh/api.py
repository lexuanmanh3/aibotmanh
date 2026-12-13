"""FastAPI routing with authorization on every project retrieval and mutation."""

from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
import secrets
import time
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Path as ApiPath
from fastapi.responses import FileResponse
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from aibotmanh.auth import Principal, authenticate, authorize, check_owner_token, owner_only, token_hash
from aibotmanh.config import RuntimeSettings
from aibotmanh.middleware import BodyLimitMiddleware
from aibotmanh.schemas import Budget, ChatMessage, Credential, Dependencies, Enqueue, KnowledgeCreate, KnowledgeReview, KnowledgeRollback, KnowledgeVersion, ManagerRequest, Memory, Pause, Project, ResearchRun, ResearchSettings, Review, Task, ToolPermission
from aibotmanh.chat import ChatService
from aibotmanh.policy import budget_summary, tool_permissions
from aibotmanh.postgres import DatabaseBusy, DatabaseUnavailable
from aibotmanh.queue import DurableQueue, Worker
from aibotmanh.registry import REGISTRY, WORKFLOW_MODES
from aibotmanh.manager import resolve
from aibotmanh import google_sheets, issue_bridge, seo_skills, workflow
from aibotmanh import tools as tool_registry
from aibotmanh.knowledge import KnowledgeService, find_item, retrieve
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import (DATABASE_CONFLICT, DATABASE_ERRORS, PostgresTarget, connect,
                              database_from_env, initialize, insertion_order)
from aibotmanh.tasks import AGENTS, TaskService, find_task, project_exists, route
from aibotmanh.system_checks import SystemCheckService, reports as system_reports
from aibotmanh.coding import CodingService,settings as coding_settings
from aibotmanh.schemas import CodingSettings,CodingRequest
from aibotmanh.research import ResearchService, settings as research_settings, reports as research_reports
from aibotmanh import openclaw
from aibotmanh import openclaw_agents as openclaw_agent_admin
from aibotmanh.providers import ConfigurationError, ProviderError, SAFE_PROVIDER_ERRORS
from aibotmanh.schemas import Input, KnowledgeToolCheck, KnowledgeToolReceipt, OpenClawAgentDelete, OpenClawAgentSpec, OpenClawAgentUpdate, OpenClawProbe, OpenClawSettings
from aibotmanh import mcp, mcp_local

ROOT = Path(__file__).resolve().parents[1]
Identity = Annotated[Principal, Depends(authenticate)]
ProjectId = Annotated[int, Query(gt=0, le=2**63-1)]
RecordId = Annotated[int, ApiPath(gt=0, le=2**63-1)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2**63-1)]


def create_app(db_path: Path | PostgresTarget | None = None, *, local_mcp_port: int | None = None):
    settings = RuntimeSettings.from_env()
    audit_instance = settings.instance_id or secrets.token_hex(16)
    path = database_from_env(ROOT) if db_path is None else db_path
    if not isinstance(path, PostgresTarget):
        path = ROOT / Path(path)

    @asynccontextmanager
    async def lifespan(application):
        check_owner_token(None)  # Validate owner secret before accepting work; no secret output.
        initialize(path)
        yield

    app = FastAPI(title="AIBotManh", version="1.2.0", lifespan=lifespan)
    mcp_configuration = mcp_local.mount(app, path, local_mcp_port) if local_mcp_port is not None else mcp.configuration
    app.state.db_path = path
    from aibotmanh.ai_connections import OAuthCallbackLogGuard, router as ai_router
    app.include_router(ai_router)
    app.state.settings = settings
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(OAuthCallbackLogGuard)
    service = TaskService(path)
    queue = DurableQueue(path, settings.worker_lease_seconds)
    knowledge_service = KnowledgeService(path)
    chat_service = ChatService(path)

    def gateway_call(operation, *args, **kwargs):
        try:
            return operation(*args, **kwargs)
        except ConfigurationError as error:
            raise HTTPException(503, str(error)) from None
        except ProviderError as error:
            reason = SAFE_PROVIDER_ERRORS.get(error.code, "OpenClaw Gateway request failed")
            raise HTTPException(502, reason) from None

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Do not reflect credentials or non-finite invalid JSON input into errors.
        return JSONResponse(status_code=422, content={'detail': 'Invalid request parameters'})

    @app.exception_handler(DatabaseBusy)
    @app.exception_handler(DatabaseUnavailable)
    async def database_temporarily_unavailable(request, error):
        return JSONResponse(status_code=503, content={'detail': 'Database temporarily unavailable'})

    @app.middleware("http")
    async def private_response_headers(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    @app.get("/")
    def home():
        return FileResponse(ROOT / "index.html", headers={'Cache-Control': 'no-store',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})

    @app.get('/assets/app.js')
    def javascript():
        return FileResponse(ROOT/'web/app.js', media_type='text/javascript')

    @app.get('/assets/styles.css')
    def stylesheet():
        return FileResponse(ROOT/'web/styles.css', media_type='text/css')

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get('/ready')
    def ready():
        try:
            with connect(path, read_only=True) as connection:
                connection.execute('SELECT 1 FROM projects LIMIT 1').fetchone()
        except DATABASE_ERRORS:
            raise HTTPException(503, 'Database unavailable') from None
        return {'status': 'ready'}

    @app.get("/api/projects")
    def projects(principal: Identity, limit: Limit = 100, offset: Offset = 0):
        with connect(path) as connection:
            if principal.owner:
                rows = connection.execute("SELECT * FROM projects ORDER BY id LIMIT ? OFFSET ?", (limit, offset))
            else:
                rows = connection.execute("SELECT * FROM projects WHERE id=? LIMIT ? OFFSET ?", (principal.project_id, limit, offset))
            return [dict(row) for row in rows]

    @app.get('/api/me')
    def me(principal: Identity):
        return {'owner': principal.owner, 'role': principal.role, 'project_id': principal.project_id}

    @app.get('/api/coding/settings')
    def coding_config(project_id: ProjectId, principal: Identity):
        authorize(principal,project_id);owner_only(principal)
        with connect(path) as db:
            project_exists(db,project_id)
            return coding_settings(db,project_id)

    @app.put('/api/coding/settings')
    def configure_coding(project_id: ProjectId, value: CodingSettings, principal: Identity):
        authorize(principal,project_id,write=True);owner_only(principal)
        return CodingService(path).configure(project_id,value.enabled,value.daily_limit)

    @app.post('/api/coding/tasks')
    def create_coding(project_id: ProjectId, value: CodingRequest, principal: Identity,idempotency_key: str | None = Header(default=None)):
        authorize(principal,project_id,write=True);owner_only(principal)
        return CodingService(path).create(project_id,value.instruction,value.paths,idempotency_key,
                                          expected_base=value.expected_base, local_result=value.local_result)

    @app.get('/api/coding/tasks')
    def coding_tasks(project_id: ProjectId, principal: Identity,limit: Limit=20):
        authorize(principal,project_id);owner_only(principal)
        with connect(path) as db:
            project_exists(db,project_id)
            return [CodingService(path).public(row) for row in db.execute('SELECT * FROM coding_runs WHERE project_id=? ORDER BY created_at DESC LIMIT ?',(project_id,limit))]

    @app.post('/api/coding/tasks/{run_id}/refresh')
    def refresh_coding(run_id: str,project_id: ProjectId, principal: Identity):
        authorize(principal,project_id);owner_only(principal)
        return CodingService(path).refresh(run_id,project_id)

    @app.get('/api/coding/controller-issues/{issue}')
    def controller_coding_receipt(issue: RecordId, project_id: ProjectId, principal: Identity,
                                  local: bool = False, retry: bool = False):
        authorize(principal, project_id)
        owner_only(principal)
        return CodingService(path).controller_issue(issue, project_id, local=local, retry=retry)

    @app.get('/api/runtime')
    def runtime_identity(principal: Identity):
        owner_only(principal)
        return {'run_mode':settings.run_mode,'instance_id':settings.instance_id}

    @app.get('/api/research/settings')
    def public_source_settings(project_id: ProjectId, principal: Identity):
        authorize(principal,project_id)
        with connect(path) as db:
            project_exists(db,project_id)
            return research_settings(db,project_id)

    @app.put('/api/research/settings')
    def configure_public_sources(project_id: ProjectId, value: ResearchSettings, principal: Identity):
        authorize(principal,project_id,write=True);owner_only(principal)
        return ResearchService(path).configure(project_id,value)

    @app.get('/api/research/runs')
    def public_reports(project_id: ProjectId, principal: Identity, limit: Limit = 20):
        authorize(principal,project_id)
        with connect(path) as db:
            project_exists(db,project_id)
            return research_reports(db,project_id,limit)

    @app.post('/api/research/runs')
    def run_public_research(project_id: ProjectId, value: ResearchRun, principal: Identity):
        authorize(principal,project_id,write=True);owner_only(principal)
        return ResearchService(path).run(project_id,value.urls)

    @app.get('/api/chat')
    def chat_history(project_id: ProjectId, principal: Identity, limit: Limit = 50, offset: Offset = 0):
        authorize(principal, project_id)
        return chat_service.history(project_id, limit, offset, include_sheet_turns=principal.owner)

    @app.post('/api/chat')
    def send_chat(project_id: ProjectId, value: ChatMessage, principal: Identity,
                  idempotency_key: str | None = Header(default=None),
                  x_chat_runtime: Literal["openclaw", "direct"] | None = Header(default=None)):
        authorize(principal, project_id, write=True)
        actor = 'owner' if principal.owner else principal.role
        return chat_service.send(project_id, value.message, actor, idempotency_key,
                                 expected_runtime=x_chat_runtime, sheet_source_ids=value.sheet_source_ids)

    @app.get('/api/google-sheets/sources')
    def sheet_sources(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return google_sheets.list_sources(path, project_id)

    @app.post('/api/google-sheets/sources', status_code=201)
    def connect_sheet_source(project_id: ProjectId, value: google_sheets.SheetSource, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return google_sheets.add_source(path, project_id, value)

    @app.delete('/api/google-sheets/sources/{source_id}')
    def disconnect_sheet_source(project_id: ProjectId, source_id: str, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return google_sheets.remove_source(path, project_id, source_id)

    @app.get('/api/google-sheets/sources/{source_id}/preview')
    def preview_sheet_source(project_id: ProjectId, source_id: str, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return google_sheets.preview(path, project_id, source_id)

    @app.get('/api/openclaw/settings')
    def openclaw_settings(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path) as db:
            project_exists(db, project_id)
            return openclaw.status_settings(db, project_id)

    @app.put('/api/openclaw/settings')
    def update_openclaw_settings(project_id: ProjectId, value: OpenClawSettings, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return openclaw.configure(path, project_id, value)

    @app.post('/api/openclaw/probe')
    def probe_openclaw(project_id: ProjectId, value: OpenClawProbe, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path) as db:
            project_exists(db, project_id)
        return gateway_call(openclaw.probe, value.gateway_url, value.token)

    @app.get('/api/openclaw/agents')
    def openclaw_agents(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path) as db:
            project_exists(db, project_id)
            config = openclaw.configuration(db, project_id)
        if not config["agent_id"]:
            return []
        gateway = gateway_call(lambda: openclaw.Gateway(
            config["gateway_url"], openclaw.credential(config["gateway_url"])))
        result = gateway_call(gateway.read, "agents.list", {})
        agents = result.get("agents")
        if not isinstance(agents, list):
            raise HTTPException(502, "Invalid OpenClaw agent list")
        return [{"id": config["agent_id"], "model": config["model"]}] if any(
            isinstance(agent, dict) and agent.get("id") == config["agent_id"] for agent in agents
        ) else []

    @app.get('/api/openclaw/inventory')
    def openclaw_inventory(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return gateway_call(openclaw.project_inventory, path, project_id)

    @app.get('/api/openclaw/managed-agents')
    def managed_openclaw_agents(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return openclaw_agent_admin.roster(path, project_id)

    @app.post('/api/openclaw/managed-agents', status_code=201)
    def create_openclaw_agent(project_id: ProjectId, value: OpenClawAgentSpec, principal: Identity,
                             idempotency_key: str | None = Header(default=None)):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return gateway_call(openclaw_agent_admin.mutate, path, project_id, "create", value, key=idempotency_key)

    @app.get('/api/openclaw/managed-agents/{agent_id}')
    def inspect_openclaw_agent(agent_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return gateway_call(openclaw_agent_admin.inspect_agent, path, project_id, agent_id)

    @app.put('/api/openclaw/managed-agents/{agent_id}')
    def update_openclaw_agent(agent_id: str, project_id: ProjectId, value: OpenClawAgentUpdate, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return gateway_call(openclaw_agent_admin.mutate, path, project_id, "update", value, agent_id)

    @app.delete('/api/openclaw/managed-agents/{agent_id}')
    def delete_openclaw_agent(agent_id: str, project_id: ProjectId, value: OpenClawAgentDelete, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return gateway_call(openclaw_agent_admin.mutate, path, project_id, "delete", value, agent_id)

    @app.post('/api/openclaw/managed-agents/{agent_id}/reconcile')
    def reconcile_openclaw_agent(agent_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return gateway_call(openclaw_agent_admin.reconcile, path, project_id, agent_id)

    @app.get('/api/openclaw/sessions')
    def openclaw_sessions(project_id: ProjectId, principal: Identity, limit: Limit = 20):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path) as db:
            project_exists(db, project_id)
            return [openclaw.public_run(row) for row in db.execute(
                "SELECT * FROM openclaw_runs WHERE project_id=? ORDER BY created_at DESC LIMIT ?", (project_id, limit),
            )]

    @app.post('/api/openclaw/chat')
    def openclaw_chat(project_id: ProjectId, value: ChatMessage, principal: Identity,
                      idempotency_key: str | None = Header(default=None)):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return chat_service.send(project_id, value.message, 'owner', idempotency_key,
                                 expected_runtime="openclaw", sheet_source_ids=value.sheet_source_ids)

    @app.get('/api/openclaw/sessions/{run_id}/history')
    def openclaw_history(run_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        return gateway_call(openclaw.run_history, path, project_id, run_id)

    @app.post('/api/openclaw/sessions/{run_id}/reconcile')
    def reconcile_openclaw(run_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return gateway_call(openclaw.run_history, path, project_id, run_id, settle_usage=True)

    @app.get('/api/openclaw/sessions/{run_id}/tools')
    def openclaw_tools(run_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path) as db:
            row = openclaw.find_run(db, project_id, run_id)
        if not row["session_id"]:
            raise HTTPException(409, "OpenClaw run has no dispatched session")
        gateway = gateway_call(openclaw.gateway_for_row, row)
        result = gateway_call(gateway.read, "tools.effective", {"sessionKey": row["session_key"]})
        return {"effective_tool_count": gateway_call(openclaw.tool_count, result)}

    @app.post('/api/openclaw/sessions/{run_id}/cancel')
    def cancel_openclaw_chat(run_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        with connect(path) as db:
            row = openclaw.find_run(db, project_id, run_id)
        if row["task_id"] is not None:
            raise HTTPException(409, "Use task cancellation for this OpenClaw run")
        return openclaw.cancel_run(path, project_id, run_id)

    @app.delete('/api/chat')
    def clear_chat(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return chat_service.clear(project_id)

    @app.get('/api/system-checks')
    def checks(project_id: ProjectId, principal: Identity, limit: Limit = 20, current_runtime: bool = False):
        authorize(principal,project_id)
        return system_reports(path,project_id,limit,runtime_instance=audit_instance if current_runtime else None)

    @app.post('/api/system-checks')
    def run_checks(project_id: ProjectId, principal: Identity):
        authorize(principal,project_id,write=True)
        owner_only(principal)
        return SystemCheckService(path).run(project_id,runtime_instance=audit_instance)

    @app.get('/api/overview')
    def overview(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            counts = {row['status']: row['count'] for row in connection.execute('SELECT status,count(*) count FROM tasks WHERE project_id=? GROUP BY status', (project_id,))}
            job_counts = {row['status']: row['count'] for row in connection.execute('SELECT status,count(*) count FROM jobs WHERE project_id=? GROUP BY status', (project_id,))}
            active = connection.execute("SELECT count(*) FROM jobs WHERE project_id=? AND status='running' AND lease_until>?", (project_id, time.time())).fetchone()[0]
            controls = connection.execute('SELECT paused FROM project_controls WHERE project_id=?', (project_id,)).fetchone()
            return {'project_id': project_id, 'tasks': counts, 'jobs': job_counts, 'active_runs': active,
                    'paused': bool(controls[0]) if controls else False, 'budget': budget_summary(connection, project_id),
                    'memory_count': connection.execute('SELECT count(*) FROM memory WHERE project_id=?', (project_id,)).fetchone()[0],
                    'artifact_count': connection.execute('SELECT count(*) FROM artifact_versions WHERE project_id=?', (project_id,)).fetchone()[0]}

    @app.get('/api/events')
    def project_events(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute('SELECT l.id,l.task_id,l.event,l.created_at FROM logs l JOIN tasks t ON t.id=l.task_id WHERE t.project_id=? ORDER BY l.id DESC LIMIT ? OFFSET ?', (project_id, limit, offset))]

    @app.get('/api/settings')
    def settings_status(project_id: ProjectId, principal: Identity):
        from aibotmanh.ai_connections import status as ai_connection_status
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            gateway = openclaw.status_settings(connection, project_id)
            openclaw_status = {key: gateway[key] for key in ("enabled", "token_configured")}
            if principal.owner:
                openclaw_status = gateway
        ai = ai_connection_status(path, project_id)
        provider = ({'configured': True, 'provider': ai['provider'], 'model': ai['resolved_model']} if ai['configured']
                    else {'configured': False, 'reason': ai['reason']})
        return {'provider': provider, 'runtime': {'max_body_bytes': settings.max_body_bytes, 'worker_lease_seconds': settings.worker_lease_seconds,'run_mode':settings.run_mode},
                'integrations': {name: {'status': 'unavailable', 'reason': 'Adapter not yet implemented/configured'}
                                 for name in ['web_search','gsc','ga4','serp','design','publishing','drive','zalo']},
                'ai_connection': ai, 'openclaw': openclaw_status, 'seo_skills': seo_skills.catalog(),
                'public_crawl': {'status':'implemented_owner_policy_required','settings_endpoint':'/api/research/settings'}}

    @app.post("/api/projects")
    def add_project(project: Project, principal: Identity):
        owner_only(principal)
        reject_secrets(project.name+'\n'+project.description)
        try:
            with connect(path) as connection:
                return {"id": connection.execute("INSERT INTO projects(name,description) VALUES(?,?) RETURNING id", (project.name, project.description)).fetchone()[0]}
        except DATABASE_CONFLICT:
            raise HTTPException(409, "Project exists") from None

    @app.get("/api/projects/{project_id}/credentials")
    def credentials(project_id: RecordId, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute("SELECT id,label,role,created_at,revoked_at FROM project_credentials WHERE project_id=? ORDER BY id", (project_id,))]

    @app.post("/api/projects/{project_id}/credentials")
    def add_credential(project_id: RecordId, value: Credential, principal: Identity):
        owner_only(principal)
        token = secrets.token_urlsafe(32)
        credential_id = secrets.token_hex(12)
        with connect(path) as connection:
            project_exists(connection, project_id)
            connection.execute("INSERT INTO project_credentials(id,project_id,token_hash,label,role) VALUES(?,?,?,?,?)", (credential_id, project_id, token_hash(token), value.label, value.role))
        # Secret is returned once to the owner; never stored in plaintext or sent to models.
        return {"id": credential_id, "token": token, "role": value.role}

    @app.delete("/api/projects/{project_id}/credentials/{credential_id}")
    def revoke_credential(project_id: RecordId, credential_id: str, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            project_exists(connection, project_id)
            if not connection.execute("UPDATE project_credentials SET revoked_at=? WHERE id=? AND project_id=? AND revoked_at IS NULL", (int(time.time()), credential_id, project_id)).rowcount:
                raise HTTPException(404, "Active credential not found")
        return {"status": "revoked"}

    @app.get("/api/agents")
    def agents(principal: Identity):
        return AGENTS

    @app.get('/api/agent-registry')
    def registry(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            result = []
            for definition in REGISTRY.values():
                active = [dict(row) for row in connection.execute("""SELECT j.id job_id,j.task_id,j.worker_id,j.lease_until,t.request
                            FROM jobs j JOIN tasks t ON t.id=j.task_id AND t.project_id=j.project_id
                            WHERE j.project_id=? AND j.status='running' AND j.lease_until>?
                            AND t.status='running' AND t.run_token=j.attempt_token AND (
                              (t.agent=? AND NOT EXISTS(SELECT 1 FROM agent_workflows w WHERE w.task_id=t.id))
                              OR EXISTS(SELECT 1 FROM agent_workflow_steps s WHERE s.job_id=j.id
                                AND s.project_id=j.project_id AND s.task_id=j.task_id AND s.role=?
                                AND s.state='running' AND s.attempt_token=j.attempt_token))""",
                            (project_id, time.time(), definition.id, definition.id))]
                external=definition.execution_mode=='github_workflow'
                mode = WORKFLOW_MODES.get(definition.id)
                model_policy = 'none'
                if external:
                    model_policy = 'repository_configured_responses_adapter'
                elif definition.execution_mode == 'text_draft':
                    model_policy = 'project_ai_connection'
                result.append({**asdict(definition), 'state': 'external' if external else 'running' if active else 'idle',
                               'active_runs': active, 'model_policy': model_policy,
                               'available': mode is not None or definition.execution_mode != 'unavailable',
                               'workflow_mode': mode,
                               'workflow_model_policy': 'project_ai_connection' if mode == 'project_model' else 'none'})
            return result

    @app.post('/api/manager/tasks')
    def manager_task(value: ManagerRequest, principal: Identity):
        reject_secrets(value.request)
        with connect(path) as connection:
            resolution = resolve(connection, principal, value.request, value.project_id)
            if resolution['status'] != 'resolved':
                return resolution
            project_id = resolution['project_id']
            agent = route(value.request)
            task_id = connection.execute('INSERT INTO tasks(project_id,request,agent) VALUES(?,?,?) RETURNING id', (project_id, value.request, agent)).fetchone()[0]
            connection.execute('INSERT INTO logs(task_id,event) VALUES(?,?)', (task_id, 'manager_created'))
            return {**resolution, 'task_id': task_id, 'agent': agent, 'task_status': 'pending', 'message': 'Đã tạo nhiệm vụ. Chưa chạy AI; chưa có thao tác bên ngoài.'}

    @app.post('/api/manager/workflows', status_code=202)
    def manager_workflow(value: workflow.WorkflowRequest, principal: Identity,
                         idempotency_key: str | None = Header(default=None)):
        with connect(path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            return workflow.create(connection, queue, principal, value, idempotency_key)

    @app.get('/api/local-bridge')
    def bridge_settings(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        return issue_bridge.settings(path, principal, project_id)

    @app.put('/api/local-bridge')
    def bridge_control(project_id: ProjectId, value: issue_bridge.BridgeSettings, principal: Identity):
        authorize(principal, project_id, write=True)
        return issue_bridge.settings(path, principal, project_id, value.mode)

    @app.post('/api/local-bridge/poll')
    def bridge_poll(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        return issue_bridge.poll(path, principal, project_id)

    @app.get("/api/tasks")
    def tasks(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute("""SELECT id,project_id,request,agent,status,result,created_at,started_at,
                         (SELECT a.id FROM artifact_versions a WHERE a.task_id=tasks.id ORDER BY a.version DESC LIMIT 1) artifact_version_id
                         FROM tasks WHERE project_id=? ORDER BY id DESC LIMIT ? OFFSET ?""", (project_id, limit, offset))]

    @app.post("/api/tasks")
    def add_task(task: Task, principal: Identity):
        authorize(principal, task.project_id, write=True)
        reject_secrets(task.request)
        with connect(path) as connection:
            project_exists(connection, task.project_id)
            agent = task.agent or route(task.request)
            task_id = connection.execute("INSERT INTO tasks(project_id,request,agent) VALUES(?,?,?) RETURNING id", (task.project_id, task.request, agent)).fetchone()[0]
            connection.execute("INSERT INTO logs(task_id,event) VALUES(?,?)", (task_id, "created"))
            return {"id": task_id, "agent": agent, "status": "pending"}

    @app.get("/api/memory")
    def memories(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute("SELECT * FROM memory WHERE project_id=? ORDER BY id DESC LIMIT ? OFFSET ?", (project_id, limit, offset))]

    @app.post("/api/memory")
    def add_memory(memory: Memory, principal: Identity):
        authorize(principal, memory.project_id, write=True)
        reject_secrets(memory.content)
        with connect(path) as connection:
            project_exists(connection, memory.project_id)
            return {"id": connection.execute("INSERT INTO memory(project_id,content) VALUES(?,?) RETURNING id", (memory.project_id, memory.content)).fetchone()[0]}

    @app.get('/api/knowledge')
    def knowledge_items(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        from aibotmanh.policy import require_tool
        authorize(principal,project_id)
        with connect(path) as connection:
            project_exists(connection,project_id)
            require_tool(connection,project_id,'knowledge.read')
            return [dict(row) for row in connection.execute(f'SELECT * FROM knowledge_items WHERE project_id=? ORDER BY {insertion_order(connection)} DESC LIMIT ? OFFSET ?', (project_id,limit,offset))]

    @app.post('/api/knowledge')
    def ingest_knowledge(project_id: ProjectId, value: KnowledgeCreate, principal: Identity):
        authorize(principal,project_id,write=True)
        return knowledge_service.create(project_id,value,principal.role)

    @app.get('/api/knowledge/search')
    def search_knowledge(project_id: ProjectId, principal: Identity, q: str = Query(min_length=1,max_length=1000), limit: int = Query(10,ge=1,le=20)):
        authorize(principal,project_id)
        with connect(path) as connection:
            project_exists(connection,project_id)
            return retrieve(connection,project_id,q,limit)

    @app.get('/api/knowledge/{item_id}/versions')
    def knowledge_versions(item_id: str, project_id: ProjectId, principal: Identity):
        from aibotmanh.policy import require_tool
        authorize(principal,project_id)
        with connect(path) as connection:
            find_item(connection,item_id,project_id)
            require_tool(connection,project_id,'knowledge.read')
            return [dict(row) for row in connection.execute('SELECT * FROM knowledge_versions WHERE item_id=? AND project_id=? ORDER BY version DESC',(item_id,project_id))]

    @app.get('/api/knowledge/{item_id}')
    def knowledge_item(item_id: str, project_id: ProjectId, principal: Identity):
        from aibotmanh.policy import require_tool
        authorize(principal,project_id)
        with connect(path) as connection:
            require_tool(connection,project_id,'knowledge.read')
            return dict(find_item(connection,item_id,project_id))

    @app.post('/api/knowledge/{item_id}/versions')
    def revise_knowledge(item_id: str, project_id: ProjectId, value: KnowledgeVersion, principal: Identity):
        authorize(principal,project_id,write=True)
        return knowledge_service.revise(item_id,project_id,value,principal.role)

    @app.post('/api/knowledge/{item_id}/review')
    def review_knowledge(item_id: str, project_id: ProjectId, value: KnowledgeReview, principal: Identity):
        authorize(principal,project_id,write=True)
        owner_only(principal)
        return knowledge_service.review(item_id,project_id,value)

    @app.post('/api/knowledge/{item_id}/rollback')
    def rollback_knowledge(item_id: str, project_id: ProjectId, value: KnowledgeRollback, principal: Identity):
        authorize(principal,project_id,write=True)
        owner_only(principal)
        return knowledge_service.rollback(item_id,project_id,value)

    @app.delete('/api/knowledge/{item_id}')
    def delete_knowledge(item_id: str, project_id: ProjectId, principal: Identity):
        authorize(principal,project_id,write=True)
        owner_only(principal)
        return knowledge_service.delete(item_id,project_id)

    @app.get("/api/tasks/{task_id}/events")
    def events(task_id: RecordId, project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            find_task(connection, task_id, project_id)
            return [dict(row) for row in connection.execute("SELECT id,event,created_at FROM logs WHERE task_id=? ORDER BY id DESC LIMIT ? OFFSET ?", (task_id, limit, offset))]

    @app.get('/api/tasks/{task_id}')
    def task_detail(task_id: RecordId, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            row = dict(find_task(connection, task_id, project_id))
            row.pop('run_token', None)
            row['workflow'] = workflow.details(connection, project_id, task_id)
            row['recovery_available']=bool(row['status']=='running' and
                (row['started_at'] is None or row['started_at']<=time.time()-300) and
                not connection.execute("SELECT 1 FROM jobs WHERE task_id=? AND project_id=? AND status='running'",(task_id,project_id)).fetchone())
            return row

    @app.post("/api/tasks/{task_id}/run")
    def run(task_id: RecordId, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        return service.run(task_id, project_id)

    @app.post("/api/tasks/{task_id}/enqueue", status_code=202)
    def enqueue(task_id: RecordId, project_id: ProjectId, value: Enqueue, principal: Identity,
                idempotency_key: str | None = Header(default=None)):
        authorize(principal, project_id, write=True)
        if not principal.owner:
            with connect(path) as connection:
                plan = workflow.get(connection, project_id, task_id)
                if plan and plan[1].get('seo_audit_sha256'):
                    owner_only(principal)
        return queue.enqueue(task_id, project_id, idempotency_key, value.max_attempts, value.acknowledge_ambiguous_cost)

    @app.put("/api/tasks/{task_id}/dependencies")
    def dependencies(task_id: RecordId, project_id: ProjectId, value: Dependencies, principal: Identity):
        authorize(principal, project_id, write=True)
        return queue.dependencies(task_id, project_id, value.task_ids)

    @app.post("/api/tasks/{task_id}/cancel")
    def cancel(task_id: RecordId, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        result = queue.cancel(task_id, project_id)
        with connect(path) as db:
            pending = db.execute("""SELECT id FROM openclaw_runs WHERE project_id=? AND task_id=?
                                  AND status IN ('cancel_requested','cancelled') ORDER BY created_at DESC LIMIT 1""",
                                 (project_id, task_id)).fetchone()
        if pending:
            result["openclaw"] = openclaw.cancel_run(path, project_id, pending["id"])
        return result

    @app.put("/api/projects/{project_id}/pause")
    def pause(project_id: RecordId, value: Pause, principal: Identity):
        owner_only(principal)
        return queue.pause(project_id, value.paused)

    @app.get("/api/jobs")
    def jobs(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute(f"""SELECT id,task_id,status,attempts,max_attempts,available_at,
                         lease_until,worker_id,error_code,created_at FROM jobs WHERE project_id=? ORDER BY {insertion_order(connection)} DESC LIMIT ? OFFSET ?""", (project_id, limit, offset))]

    @app.get('/api/tasks/{task_id}/artifacts')
    def artifacts(task_id: RecordId, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            find_task(connection, task_id, project_id)
            return [dict(row) for row in connection.execute('SELECT * FROM artifact_versions WHERE task_id=? AND project_id=? ORDER BY version DESC', (task_id, project_id))]

    @app.get('/api/budget')
    def get_budget(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return budget_summary(connection, project_id)

    @app.put('/api/projects/{project_id}/budget')
    def set_budget(project_id: RecordId, value: Budget, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            project_exists(connection, project_id)
            connection.execute('INSERT INTO project_budgets(project_id,request_limit,output_token_limit) VALUES(?,?,?) ON CONFLICT(project_id) DO UPDATE SET request_limit=excluded.request_limit,output_token_limit=excluded.output_token_limit', (project_id, value.request_limit, value.output_token_limit))
            return budget_summary(connection, project_id)

    @app.get('/api/usage')
    def usage(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            result=[]
            rows = connection.execute(f"""SELECT task_id,source,max_output_tokens,state,actual_input_tokens,actual_output_tokens,model,provider,created_at
                FROM (
                    SELECT task_id,'task' AS source,max_output_tokens,state,actual_input_tokens,actual_output_tokens,model,provider,created_at,{insertion_order(connection)} AS sort_id
                    FROM usage_reservations WHERE project_id=?
                    UNION ALL
                    SELECT NULL AS task_id,CASE WHEN substr(id,1,6)='probe-' THEN 'model_test' ELSE 'chat' END AS source,
                           max_output_tokens,state,actual_input_tokens,actual_output_tokens,model,provider,created_at,{insertion_order(connection)} AS sort_id
                    FROM chat_usage WHERE project_id=?
                ) AS ledger ORDER BY created_at DESC, sort_id DESC LIMIT ? OFFSET ?""", (project_id, project_id, limit, offset))
            for row in rows:
                item=dict(row)
                try:
                    reject_secrets(item['model']+'\n'+item['provider'])
                except HTTPException:
                    item['model']='[redacted]';item['provider']='[redacted]'
                result.append(item)
            return result

    @app.get('/api/permissions')
    def permissions(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return tool_permissions(connection, project_id)

    @app.put('/api/projects/{project_id}/permissions')
    def set_permission(project_id: RecordId, value: ToolPermission, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            project_exists(connection, project_id)
            connection.execute('INSERT INTO project_tool_permissions(project_id,tool,enabled) VALUES(?,?,?) ON CONFLICT(project_id,tool) DO UPDATE SET enabled=excluded.enabled', (project_id, value.tool, int(value.enabled)))
        return {'tool': value.tool, 'enabled': value.enabled}

    @app.get('/api/tools')
    def tools_catalog(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path, read_only=True) as connection:
            project_exists(connection, project_id)
            return tool_registry.catalog(connection, project_id)

    @app.get('/api/mcp/settings')
    def mcp_settings(project_id: ProjectId, principal: Identity):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path, read_only=True) as connection:
            project_exists(connection, project_id)
            return mcp.status(connection, project_id, configure=mcp_configuration)

    @app.post('/api/mcp/catalog')
    def mcp_catalog(project_id: ProjectId, principal: Identity, _: Input):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return mcp.action(path, project_id, configure=mcp_configuration)

    @app.post('/api/mcp/check')
    def mcp_check(project_id: ProjectId, principal: Identity, _: Input):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return mcp.action(path, project_id, execute=True, configure=mcp_configuration)

    @app.get('/api/tools/checks')
    def tool_checks(project_id: ProjectId, principal: Identity, limit: Limit = 20):
        authorize(principal, project_id)
        owner_only(principal)
        with connect(path, read_only=True) as connection:
            project_exists(connection, project_id)
            return tool_registry.checks(connection, project_id, limit)

    @app.post('/api/tools/knowledge.read/check', response_model=KnowledgeToolReceipt)
    def check_knowledge_tool(project_id: ProjectId, value: KnowledgeToolCheck, principal: Identity):
        authorize(principal, project_id, write=True)
        owner_only(principal)
        with connect(path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            project_exists(connection, project_id)
            return tool_registry.check_knowledge(connection, project_id, value)

    @app.get('/api/approvals')
    def approvals(project_id: ProjectId, principal: Identity, limit: Limit = 100, offset: Offset = 0):
        authorize(principal, project_id)
        with connect(path) as connection:
            project_exists(connection, project_id)
            return [dict(row) for row in connection.execute(f'SELECT * FROM approvals WHERE project_id=? ORDER BY {insertion_order(connection)} DESC LIMIT ? OFFSET ?', (project_id, limit, offset))]

    @app.delete('/api/approvals/{approval_id}')
    def revoke_approval(approval_id: str, project_id: ProjectId, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            if not connection.execute("UPDATE approvals SET status='revoked' WHERE id=? AND project_id=? AND status='approved'", (approval_id, project_id)).rowcount:
                raise HTTPException(404, 'Active approval not found in project')
        return {'status': 'revoked'}

    @app.post("/api/worker/run-once")
    def run_once(project_id: ProjectId, principal: Identity):
        owner_only(principal)
        with connect(path) as connection:
            project_exists(connection, project_id)
        return Worker(path).run_once(project_id)

    @app.post("/api/tasks/{task_id}/recover")
    def recover(task_id: RecordId, project_id: ProjectId, principal: Identity):
        authorize(principal, project_id, write=True)
        return service.recover(task_id, project_id)

    @app.post("/api/tasks/{task_id}/review")
    def review(task_id: RecordId, value: Review, project_id: ProjectId, principal: Identity):
        # Approval is an owner action, not an editor/model privilege.
        authorize(principal, project_id, write=True)
        owner_only(principal)
        return service.review(task_id, project_id, value)

    return app
