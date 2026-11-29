"""Reproduce original MVP behavior in an isolated temporary DB, never with real keys."""

from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient


def main():
    source = subprocess.run(["git", "show", "06080a0:app.py"], check=True, capture_output=True, encoding="utf-8").stdout
    observations = {}
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)
        original = path / "baseline.py"
        original.write_text(source, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_"))}
        env.update(DB_PATH=str(path / "original.db"), APP_TOKEN="baseline-test-only")
        with patch.dict(os.environ, env, clear=True):
            spec = importlib.util.spec_from_file_location("baseline", original)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            observations["import_creates_database"] = (path / "original.db").exists()
            with TestClient(module.app, raise_server_exceptions=False) as client:
                client.headers["Authorization"] = "Bearer baseline-test-only"
                observations["short_token_accepted_status"] = client.get("/api/projects").status_code
                observations["whitespace_project_status"] = client.post("/api/projects", json={"name": "   "}).status_code
                observations["whitespace_task_status"] = client.post("/api/tasks", json={"project_id": 1, "request": "   "}).status_code
                observations["nonexistent_project_list_status"] = client.get("/api/tasks?project_id=999999").status_code
                observations["run_without_credentials_status"] = client.post("/api/tasks/1/run").status_code
                try:
                    module.auth("Bearer tiếng-Việt")
                    observations["unicode_auth"] = "unexpected success"
                except Exception as error:
                    observations["unicode_auth"] = type(error).__name__
    result = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "baseline_commit": "06080a0",
              "scope": "Historical code with isolated test fixtures, no real AI calls", "observations": observations}
    destination = Path("docs/reports/baseline.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
