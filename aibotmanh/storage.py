"""SQLite storage and additive migrations for the local single-owner MVP."""

from contextlib import contextmanager
import sqlite3
from pathlib import Path


@contextmanager
def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(path: Path):
    with connect(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("PRAGMA user_version").fetchone()[0] > 2:
            raise RuntimeError("Database schema is newer than this application")
        statements = [
            "CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,description TEXT NOT NULL)",
            """CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id),
               request TEXT NOT NULL,agent TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',result TEXT,
               created_at TEXT DEFAULT CURRENT_TIMESTAMP)""",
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
        ]
        for statement in statements:
            connection.execute(statement)
        task_columns = {row[1] for row in connection.execute("PRAGMA table_info(tasks)")}
        for column in ("run_token TEXT", "started_at INTEGER"):
            if column.split()[0] not in task_columns:
                connection.execute("ALTER TABLE tasks ADD COLUMN " + column)
        connection.execute("CREATE INDEX IF NOT EXISTS tasks_project_id_id ON tasks(project_id,id)")
        connection.execute("CREATE INDEX IF NOT EXISTS memory_project_id_id ON memory(project_id,id)")
        connection.execute("CREATE INDEX IF NOT EXISTS logs_task_id_id ON logs(task_id,id)")
        connection.execute("CREATE INDEX IF NOT EXISTS reviews_task_id_id ON task_reviews(task_id,id)")
        connection.execute("INSERT OR IGNORE INTO projects(name,description) VALUES(?,?)",
                           ("VIMICRO", "Nông nghiệp; SEO và nội dung thực tế cho nhà vườn"))
        project_id = connection.execute("SELECT id FROM projects WHERE name='VIMICRO'").fetchone()[0]
        # Existing editorial policies from this repository; not research facts.
        for policy in ["Bắt đầu từ insight nhà vườn, không quảng cáo gượng ép.",
                       "Không tự bịa kiến thức kỹ thuật hoặc công dụng sản phẩm.",
                       "Headline mới cần angle mới; hình ảnh chân thật."]:
            connection.execute("""INSERT INTO memory(project_id,content) SELECT ?,?
                                WHERE NOT EXISTS(SELECT 1 FROM memory WHERE project_id=? AND content=?)""",
                               (project_id, policy, project_id, policy))
        connection.execute("CREATE INDEX IF NOT EXISTS credentials_project ON project_credentials(project_id,id)")
        connection.execute("PRAGMA user_version=2")
