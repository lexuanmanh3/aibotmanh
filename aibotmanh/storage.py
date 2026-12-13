"""Database selection, shared schema and SQLite migrations."""

from contextlib import contextmanager
import hashlib
import os
import re
import secrets
import sqlite3
from pathlib import Path

from aibotmanh import postgres
from aibotmanh.postgres import PostgresTarget

SCHEMA_VERSION = 17
DATABASE_ERRORS = (sqlite3.Error, postgres.DatabaseError)
DATABASE_BUSY = (sqlite3.OperationalError, postgres.DatabaseBusy, postgres.DatabaseUnavailable)
DATABASE_CONFLICT = (sqlite3.IntegrityError, postgres.DatabaseConflict)
IDENTITY_TABLES = frozenset(('projects', 'tasks', 'memory', 'logs', 'task_reviews',
                             'knowledge_events', 'research_requests', 'chat_messages'))
ORDERED_TABLES = frozenset(('jobs', 'usage_reservations', 'chat_usage', 'approvals',
                            'artifact_versions', 'knowledge_items', 'knowledge_versions'))


def database_from_env(root):
    dsn = os.getenv('AIBOTMANH_DATABASE_URL')
    if dsn:
        return PostgresTarget(dsn)
    return root / os.getenv('DB_PATH', 'data/workspace.db')


def is_postgres(connection):
    return isinstance(connection, postgres.PostgresConnection)


def insertion_order(connection):
    return postgres.ORDER_COLUMN if is_postgres(connection) else 'rowid'


@contextmanager
def connect(path: Path | PostgresTarget, *, read_only=False):
    if isinstance(path, PostgresTarget):
        with postgres.connect(path, read_only=read_only) as connection:
            yield connection
        return
    if read_only:
        connection = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True, timeout=2)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            if read_only:
                connection.execute('PRAGMA query_only=ON')
                connection.execute('BEGIN')
            yield connection
    finally:
        connection.close()


WORKFLOW_STEP_TABLE = """CREATE TABLE IF NOT EXISTS agent_workflow_steps(
    job_id TEXT NOT NULL REFERENCES jobs(id),project_id INTEGER NOT NULL REFERENCES projects(id),
    task_id INTEGER NOT NULL REFERENCES tasks(id),role TEXT NOT NULL,graph_hash TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','running','succeeded','blocked','failed','cancelled')),
    attempt_token TEXT,attempts INTEGER NOT NULL DEFAULT 0,result TEXT,draft TEXT,
    PRIMARY KEY(job_id,role))"""

GOOGLE_SHEETS_TABLES = (
    """CREATE TABLE IF NOT EXISTS google_sheet_sources(id TEXT PRIMARY KEY,
       project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
       label TEXT NOT NULL, workbook TEXT NOT NULL, gid INTEGER NOT NULL, cell_range TEXT NOT NULL,
       UNIQUE(project_id,workbook,gid,cell_range))""",
    """CREATE TABLE IF NOT EXISTS chat_sheet_evidence(message_id INTEGER PRIMARY KEY
       REFERENCES chat_messages(id) ON DELETE CASCADE, sources_json TEXT NOT NULL)""",
)

TOOL_CHECK_TABLE = """CREATE TABLE IF NOT EXISTS tool_checks(id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE, tool_id TEXT NOT NULL,
    tool_version TEXT NOT NULL, agent_id TEXT NOT NULL, checked_at REAL NOT NULL,
    status TEXT NOT NULL, match_count INTEGER NOT NULL CHECK(match_count>=0))"""
TOOL_CHECK_INDEX = 'CREATE INDEX IF NOT EXISTS tool_checks_scope ON tool_checks(project_id, tool_id, checked_at)'

TABLES = (
    "CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,description TEXT NOT NULL)",
    TOOL_CHECK_TABLE,
    """CREATE TABLE IF NOT EXISTS coding_settings(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       enabled INTEGER NOT NULL DEFAULT 0,daily_limit INTEGER NOT NULL DEFAULT 3)""",
    """CREATE TABLE IF NOT EXISTS coding_runs(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       instruction TEXT NOT NULL,paths_json TEXT NOT NULL,idempotency_key TEXT NOT NULL,payload_hash TEXT NOT NULL,
       base_sha TEXT,status TEXT NOT NULL,created_at REAL NOT NULL,updated_at REAL NOT NULL,
       remote_json TEXT NOT NULL DEFAULT '{}',UNIQUE(project_id,idempotency_key))""",
    """CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id),
       request TEXT NOT NULL,agent TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',result TEXT,
       created_at TEXT DEFAULT CURRENT_TIMESTAMP,run_token TEXT,started_at INTEGER)""",
    """CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id),
       content TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS logs(id INTEGER PRIMARY KEY,task_id INTEGER REFERENCES tasks(id),
       event TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS task_reviews(id INTEGER PRIMARY KEY,task_id INTEGER NOT NULL REFERENCES tasks(id),
       action TEXT NOT NULL CHECK(action IN ('approve','revise')),feedback TEXT NOT NULL,
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS project_credentials(
       id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),token_hash TEXT UNIQUE NOT NULL,
       label TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('reader','editor')),
       created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,revoked_at INTEGER)""",
    """CREATE TABLE IF NOT EXISTS project_controls(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       paused INTEGER NOT NULL DEFAULT 0 CHECK(paused IN (0,1)))""",
    """CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER NOT NULL REFERENCES tasks(id),status TEXT NOT NULL,
       idempotency_key TEXT NOT NULL,payload_hash TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,
       max_attempts INTEGER NOT NULL,available_at REAL NOT NULL,lease_until REAL,attempt_token TEXT,
       worker_id TEXT,external_started_at REAL,error_code TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,
       UNIQUE(project_id,idempotency_key))""",
    """CREATE TABLE IF NOT EXISTS task_dependencies(project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER NOT NULL REFERENCES tasks(id),depends_on INTEGER NOT NULL REFERENCES tasks(id),
       PRIMARY KEY(task_id,depends_on),CHECK(task_id<>depends_on))""",
    """CREATE TABLE IF NOT EXISTS project_budgets(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       request_limit INTEGER NOT NULL DEFAULT 100,output_token_limit INTEGER NOT NULL DEFAULT 200000,
       CHECK(request_limit>=0),CHECK(output_token_limit>=0))""",
    """CREATE TABLE IF NOT EXISTS usage_reservations(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER NOT NULL REFERENCES tasks(id),max_output_tokens INTEGER NOT NULL,
       state TEXT NOT NULL,dispatched_at REAL,actual_input_tokens INTEGER,actual_output_tokens INTEGER,
       model TEXT NOT NULL,provider TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS project_tool_permissions(project_id INTEGER NOT NULL REFERENCES projects(id),
       tool TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),PRIMARY KEY(project_id,tool))""",
    """CREATE TABLE IF NOT EXISTS artifact_versions(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER NOT NULL REFERENCES tasks(id),version INTEGER NOT NULL,kind TEXT NOT NULL,
       content TEXT NOT NULL,content_hash TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       UNIQUE(task_id,version))""",
    """CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER NOT NULL REFERENCES tasks(id),artifact_version_id TEXT NOT NULL REFERENCES artifact_versions(id),
       content_hash TEXT NOT NULL,action TEXT NOT NULL,destination TEXT NOT NULL,expires_at REAL NOT NULL,
       status TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS knowledge_items(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       title TEXT NOT NULL,kind TEXT NOT NULL,status TEXT NOT NULL,current_version TEXT,
       expires_at REAL,confirmed_by TEXT,attestation TEXT,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       UNIQUE(project_id,id))""",
    """CREATE TABLE IF NOT EXISTS knowledge_versions(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL,item_id TEXT NOT NULL,
       version INTEGER NOT NULL,content TEXT NOT NULL,content_hash TEXT NOT NULL,source_label TEXT NOT NULL,
       source_url TEXT NOT NULL,source_status TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
       FOREIGN KEY(project_id,item_id) REFERENCES knowledge_items(project_id,id),UNIQUE(item_id,version))""",
    """CREATE TABLE IF NOT EXISTS knowledge_events(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       item_id TEXT NOT NULL REFERENCES knowledge_items(id),version_id TEXT,event TEXT NOT NULL,
       actor_role TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(version_id UNINDEXED,content,tokenize='unicode61 remove_diacritics 2')",
    """CREATE TABLE IF NOT EXISTS system_check_reports(id TEXT PRIMARY KEY,
       project_id INTEGER NOT NULL REFERENCES projects(id),created_at REAL NOT NULL,
       status TEXT NOT NULL,report_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS research_settings(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       version TEXT NOT NULL,hosts_json TEXT NOT NULL,enabled INTEGER NOT NULL,attestation TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS research_runs(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       policy_version TEXT NOT NULL,status TEXT NOT NULL,started_at REAL NOT NULL,lease_until REAL NOT NULL,report_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS research_requests(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       run_id TEXT NOT NULL REFERENCES research_runs(id),dispatched_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS chat_messages(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       role TEXT NOT NULL CHECK(role IN ('user','assistant')),content TEXT NOT NULL,
       model TEXT NOT NULL DEFAULT '',actor_role TEXT NOT NULL DEFAULT '',created_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS chat_usage(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       message_id INTEGER REFERENCES chat_messages(id) ON DELETE SET NULL,max_output_tokens INTEGER NOT NULL,
       state TEXT NOT NULL,dispatched_at REAL,actual_input_tokens INTEGER,actual_output_tokens INTEGER,
       model TEXT NOT NULL,provider TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS openclaw_settings(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       revision TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),gateway_url TEXT NOT NULL,
       agent_id TEXT NOT NULL,model TEXT NOT NULL,max_tokens INTEGER NOT NULL CHECK(max_tokens BETWEEN 1 AND 2000))""",
    """CREATE TABLE IF NOT EXISTS openclaw_agent_owners(gateway_url TEXT NOT NULL,agent_id TEXT NOT NULL,
       project_id INTEGER NOT NULL REFERENCES projects(id),PRIMARY KEY(gateway_url,agent_id))""",
    """CREATE TABLE IF NOT EXISTS openclaw_managed_agents(
       id TEXT PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id), gateway_url TEXT NOT NULL,
       request_key TEXT NOT NULL, name TEXT NOT NULL, model TEXT NOT NULL,
       operation TEXT NOT NULL CHECK(operation IN ('create','update','delete')),
       status TEXT NOT NULL CHECK(status IN ('pending','unknown','ready','removed')),
       revision TEXT NOT NULL, updated_at REAL NOT NULL, UNIQUE(project_id,request_key),
       FOREIGN KEY(gateway_url,id) REFERENCES openclaw_agent_owners(gateway_url,agent_id))""",
    """CREATE TABLE IF NOT EXISTS openclaw_runs(id TEXT PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id),
       task_id INTEGER REFERENCES tasks(id),reservation_id TEXT NOT NULL UNIQUE,request_key TEXT,
       gateway_url TEXT NOT NULL,session_key TEXT NOT NULL UNIQUE,session_id TEXT,
       status TEXT NOT NULL,created_at REAL NOT NULL,history_cleared INTEGER NOT NULL DEFAULT 0,
       UNIQUE(project_id,request_key))""",
    """CREATE TABLE IF NOT EXISTS agent_workflows(task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
       project_id INTEGER NOT NULL REFERENCES projects(id),request_key TEXT NOT NULL,request_hash TEXT NOT NULL,
       plan TEXT NOT NULL,options TEXT NOT NULL,UNIQUE(project_id,request_key))""",
    """CREATE TABLE IF NOT EXISTS agent_workflow_results(
       job_id TEXT PRIMARY KEY REFERENCES jobs(id),artifact_id TEXT UNIQUE REFERENCES artifact_versions(id),
       report TEXT NOT NULL,learning_decision TEXT)""",
    WORKFLOW_STEP_TABLE,
    """CREATE TABLE IF NOT EXISTS issue_bridge_controls(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       mode TEXT NOT NULL,revision INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS issue_bridge_receipts(issue_number INTEGER PRIMARY KEY,
       project_id INTEGER NOT NULL REFERENCES projects(id),task_id INTEGER NOT NULL UNIQUE REFERENCES tasks(id),
       request_hash TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS ai_project_settings(project_id INTEGER PRIMARY KEY REFERENCES projects(id),
       mode TEXT NOT NULL,model TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 0,
       cloud_project TEXT NOT NULL DEFAULT '',location TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS ai_provider_keys(
       project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
       mode TEXT NOT NULL CHECK(mode IN ('vilao_key','openai_key','gemini_key')),
       sealed BLOB NOT NULL, PRIMARY KEY(project_id,mode))""",
    """CREATE TABLE IF NOT EXISTS ai_oauth_host(id INTEGER PRIMARY KEY CHECK(id=1),host_id TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ai_oauth_attempts(project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
       mode TEXT NOT NULL,state_hash TEXT NOT NULL UNIQUE,selection_revision INTEGER NOT NULL,
       expires_at REAL NOT NULL,claimed INTEGER NOT NULL DEFAULT 0,sealed BLOB NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ai_oauth_tokens(project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
       mode TEXT NOT NULL,token_id TEXT NOT NULL,sealed BLOB NOT NULL,refresh_claim TEXT)""",
    *GOOGLE_SHEETS_TABLES,
)

INDEXES = (
    "CREATE INDEX IF NOT EXISTS tasks_project_id_id ON tasks(project_id,id)",
    "CREATE INDEX IF NOT EXISTS memory_project_id_id ON memory(project_id,id)",
    "CREATE INDEX IF NOT EXISTS logs_task_id_id ON logs(task_id,id)",
    "CREATE INDEX IF NOT EXISTS reviews_task_id_id ON task_reviews(task_id,id)",
    "CREATE INDEX IF NOT EXISTS credentials_project ON project_credentials(project_id,id)",
    "CREATE INDEX IF NOT EXISTS jobs_ready ON jobs(status,available_at,project_id)",
    "CREATE INDEX IF NOT EXISTS jobs_task ON jobs(project_id,task_id,status)",
    "CREATE INDEX IF NOT EXISTS usage_project ON usage_reservations(project_id,state)",
    "CREATE INDEX IF NOT EXISTS artifacts_project_task ON artifact_versions(project_id,task_id,version)",
    "CREATE INDEX IF NOT EXISTS approvals_task ON approvals(project_id,task_id,status)",
    "CREATE INDEX IF NOT EXISTS knowledge_project_status ON knowledge_items(project_id,status)",
    "CREATE INDEX IF NOT EXISTS knowledge_versions_scope ON knowledge_versions(project_id,item_id,version)",
    'CREATE INDEX IF NOT EXISTS system_reports_scope ON system_check_reports(project_id,created_at)',
    'CREATE INDEX IF NOT EXISTS research_runs_scope ON research_runs(project_id,started_at)',
    'CREATE INDEX IF NOT EXISTS research_requests_budget ON research_requests(project_id,dispatched_at)',
    'CREATE INDEX IF NOT EXISTS chat_messages_project ON chat_messages(project_id,id)',
    'CREATE INDEX IF NOT EXISTS chat_usage_project ON chat_usage(project_id,state)',
    'CREATE INDEX IF NOT EXISTS openclaw_runs_scope ON openclaw_runs(project_id,created_at)',
    TOOL_CHECK_INDEX,
)


def schema_version(connection):
    if is_postgres(connection):
        row = connection.execute('SELECT version FROM aibotmanh_schema WHERE id=1').fetchone()
        return row[0] if row else 0
    return connection.execute('PRAGMA user_version').fetchone()[0]


def _postgres_definition(statement):
    table = statement.split('IF NOT EXISTS ',1)[1].split('(')[0].split()[0]
    if table == 'knowledge_fts':
        return """CREATE TABLE knowledge_fts (
                  version_id TEXT PRIMARY KEY REFERENCES knowledge_versions(id) ON DELETE CASCADE,
                  content TEXT NOT NULL,
                  document TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple',content)) STORED)"""
    ddl = statement.replace('IF NOT EXISTS ', '')
    if table in IDENTITY_TABLES:
        ddl = ddl.replace('id INTEGER PRIMARY KEY', 'id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY', 1)
    ddl = re.sub(r'\b(INTEGER|REAL|BLOB)\b', lambda match: {
        'INTEGER': 'BIGINT', 'REAL': 'DOUBLE PRECISION', 'BLOB': 'BYTEA',
    }[match[0]], ddl)
    ddl = ddl.replace('DEFAULT CURRENT_TIMESTAMP',
                      """DEFAULT (to_char(CURRENT_TIMESTAMP,'YYYY-MM-DD HH24:MI:SS'))""")
    if table in ORDERED_TABLES:
        ddl = ddl.rstrip()[:-1] + f', {postgres.ORDER_COLUMN} BIGINT GENERATED BY DEFAULT AS IDENTITY UNIQUE)'
    return ddl


def require_empty_postgres(connection):
    if connection.execute("""SELECT 1 FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relkind IN ('r','p','v','m','f','S')
        AND n.nspname <> 'information_schema' AND left(n.nspname,3)<>'pg_' LIMIT 1""").fetchone():
        raise RuntimeError('PostgreSQL target must be empty or use the current AIBotManh schema')


def initialize_postgres(connection, *, importing=False):
    """Initialize a dedicated database, or apply a supported additive upgrade."""
    connection.execute('BEGIN IMMEDIATE')
    existing = connection.execute("SELECT to_regclass('public.aibotmanh_schema')").fetchone()[0]
    if existing and not importing:
        version = schema_version(connection)
        if version == SCHEMA_VERSION:
            return
        if version in (14, 15, 16):
            if version == 14:
                for statement in GOOGLE_SHEETS_TABLES:
                    connection.execute(_postgres_definition(statement))
            connection.execute(_postgres_definition(TOOL_CHECK_TABLE).replace(
                'CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))
            connection.execute(TOOL_CHECK_INDEX)
            connection.execute(_postgres_definition(WORKFLOW_STEP_TABLE).replace(
                'CREATE TABLE ', 'CREATE TABLE IF NOT EXISTS ', 1))
            connection.execute('UPDATE aibotmanh_schema SET version=? WHERE id=1', (SCHEMA_VERSION,))
            return
    require_empty_postgres(connection)
    for statement in TABLES:
        connection.execute(_postgres_definition(statement))
    for statement in INDEXES:
        connection.execute(statement)
    connection.execute('CREATE INDEX knowledge_fts_document ON knowledge_fts USING GIN (document)')
    connection.execute('CREATE INDEX jobs_task_order ON jobs(task_id,_storage_order DESC)')
    connection.execute('CREATE TABLE aibotmanh_schema(id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL)')
    connection.execute('INSERT INTO aibotmanh_schema VALUES(1,?)', (SCHEMA_VERSION,))
    if not importing:
        _seed_workspace(connection)


def _seed_workspace(connection):
    connection.execute("INSERT INTO projects(name,description) VALUES(?,?) ON CONFLICT DO NOTHING",
                       ("VIMICRO", "Nông nghiệp; SEO và nội dung thực tế cho nhà vườn"))
    project_id = connection.execute("SELECT id FROM projects WHERE name='VIMICRO'").fetchone()[0]
    # Existing editorial policies from this repository; not research facts.
    for policy in ["Bắt đầu từ insight nhà vườn, không quảng cáo gượng ép.",
                   "Không tự bịa kiến thức kỹ thuật hoặc công dụng sản phẩm.",
                   "Headline mới cần angle mới; hình ảnh chân thật."]:
        connection.execute("""INSERT INTO memory(project_id,content) SELECT ?,?
                            WHERE NOT EXISTS(SELECT 1 FROM memory WHERE project_id=? AND content=?)""",
                           (project_id, policy, project_id, policy))


def initialize(path):
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if isinstance(path, PostgresTarget):
            initialize_postgres(connection)
            return
        if schema_version(connection) > SCHEMA_VERSION:
            raise RuntimeError("Database schema is newer than this application")
        for statement in TABLES:
            connection.execute(statement)
        selection_columns = {row[1] for row in connection.execute("PRAGMA table_info(ai_project_settings)")}
        for column in ("revision INTEGER NOT NULL DEFAULT 0", "cloud_project TEXT NOT NULL DEFAULT ''",
                       "location TEXT NOT NULL DEFAULT ''"):
            if column.split()[0] not in selection_columns:
                connection.execute("ALTER TABLE ai_project_settings ADD COLUMN " + column)
        task_columns = {row[1] for row in connection.execute("PRAGMA table_info(tasks)")}
        for column in ("run_token TEXT", "started_at INTEGER"):
            if column.split()[0] not in task_columns:
                connection.execute("ALTER TABLE tasks ADD COLUMN " + column)
        for statement in INDEXES:
            connection.execute(statement)
        _seed_workspace(connection)
        # Preserve existing result text as an immutable legacy artifact. This grants no
        # publication approval, even for old tasks with status=approved.
        for task in connection.execute("SELECT id,project_id,result FROM tasks WHERE result IS NOT NULL AND project_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM artifact_versions a WHERE a.task_id=tasks.id)").fetchall():
            connection.execute("INSERT INTO artifact_versions(id,project_id,task_id,version,kind,content,content_hash) VALUES(?,?,?,1,'legacy_draft',?,?)",
                               (secrets.token_hex(16), task['project_id'], task['id'], task['result'], hashlib.sha256(task['result'].encode()).hexdigest()))
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
