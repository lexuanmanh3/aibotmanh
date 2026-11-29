-- Exact table definitions from app.py at baseline 06080a0; test fixture only.
CREATE TABLE projects(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL,description TEXT NOT NULL);
CREATE TABLE tasks(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id),request TEXT NOT NULL,agent TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',result TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE memory(id INTEGER PRIMARY KEY,project_id INTEGER REFERENCES projects(id),content TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE logs(id INTEGER PRIMARY KEY,task_id INTEGER REFERENCES tasks(id),event TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
