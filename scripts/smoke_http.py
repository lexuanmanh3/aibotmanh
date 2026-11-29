"""Start the actual Uvicorn server on loopback, check real HTTP, stop and clean up."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    token = secrets.token_urlsafe(32)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(path, body=None, authenticated=True):
        headers = {"Content-Type": "application/json"}
        if authenticated:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with opener.open(req, timeout=2) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()
    checks = []
    with tempfile.TemporaryDirectory() as directory:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_"))}
        env.update(APP_TOKEN=token, DB_PATH=str(Path(directory) / "smoke.db"))
        with tempfile.TemporaryFile() as log:
            server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", str(port)],
                                      cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError("Uvicorn exited before becoming ready")
                    try:
                        if request("/health", authenticated=False)[0] == 200:
                            break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Uvicorn readiness timeout")
                def check(name, condition):
                    if not condition:
                        raise AssertionError(name)
                    checks.append(name)
                check("public liveness HTTP 200", request("/health", authenticated=False)[0] == 200)
                status, html = request("/", authenticated=False)
                check("real dashboard served", status == 200 and b"AIBotManh" in html)
                check("unauthenticated API HTTP 401", request("/api/projects", authenticated=False)[0] == 401)
                status, body = request("/api/projects")
                projects = json.loads(body)
                check("VIMICRO bootstrap present", status == 200 and projects[0]["name"] == "VIMICRO")
                project = projects[0]["id"]
                status, body = request("/api/tasks", {"project_id": project, "request": "SMOKE TEST ONLY: SEO draft"})
                task = json.loads(body)["id"]
                check("task persisted pending", status == 200 and json.loads(body)["status"] == "pending")
                check("missing credentials HTTP 503", request(f"/api/tasks/{task}/run?project_id={project}", {})[0] == 503)
                status, body = request(f"/api/tasks?project_id={project}")
                check("task remains pending after config error", status == 200 and json.loads(body)[0]["status"] == "pending")
                check("invalid whitespace HTTP 422", request("/api/projects", {"name": " "})[0] == 422)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "scope": "Actual Uvicorn and HTTP; isolated test database; no live AI call",
              "passed": len(checks), "checks": checks}
    destination = ROOT / "docs/reports/http-smoke.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: {len(checks)} real HTTP smoke checks; server stopped and test database removed")


if __name__ == "__main__":
    main()
