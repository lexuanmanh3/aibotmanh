"""Start the actual Uvicorn server on loopback, check real HTTP, stop and clean up."""

import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--postgres', action='store_true', help='Use a dedicated empty PostgreSQL fixture database')
    args = parser.parse_args()
    postgres_url = None
    if args.postgres:
        sys.path.insert(0, str(ROOT))
        from aibotmanh.storage import PostgresTarget, connect, require_empty_postgres
        postgres_url = os.getenv('AIBOTMANH_POSTGRES_TEST_URL', '')
        if not postgres_url:
            parser.error('Set AIBOTMANH_POSTGRES_TEST_URL to a dedicated empty database')
        with connect(PostgresTarget(postgres_url), read_only=True) as fixture:
            require_empty_postgres(fixture)
    token = secrets.token_urlsafe(32)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def request(path, body=None, authenticated=True, extra_headers=None):
        headers = {"Content-Type": "application/json"}
        headers.update(extra_headers or {})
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
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_", "AIBOTMANH_OAUTH_",
               "AIBOTMANH_GOOGLE_", "AIBOTMANH_CHATGPT_OAUTH_", "AIBOTMANH_OPENAI_", "AIBOTMANH_GEMINI_", "AIBOTMANH_BRIDGE_",
               "CODING_GITHUB_TOKEN"))}
        env.update(APP_TOKEN=token, DB_PATH=str(Path(directory) / "smoke.db"))
        env.pop("AIBOTMANH_DATABASE_URL", None)
        if postgres_url:
            env["AIBOTMANH_DATABASE_URL"] = postgres_url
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
                queue_url = f"/api/tasks/{task}/enqueue?project_id={project}"
                status, body = request(queue_url, {}, extra_headers={"Idempotency-Key": "http-smoke-test-event"})
                queued = json.loads(body)
                check("durable job accepted HTTP 202", status == 202 and queued["status"] == "queued")
                status, body = request(queue_url, {}, extra_headers={"Idempotency-Key": "http-smoke-test-event"})
                check("duplicate event reuses job", status == 202 and json.loads(body)["job_id"] == queued["job_id"] and json.loads(body)["deduplicated"])
                status, body = request(f"/api/worker/run-once?project_id={project}", {})
                check("worker missing credentials explicitly blocked", status == 200 and json.loads(body)["status"] == "blocked")
                status, body = request(f"/api/jobs?project_id={project}")
                check("worker blocked state persisted", status == 200 and json.loads(body)[0]["status"] == "blocked")
                check("cancel blocked task is real action", request(f"/api/tasks/{task}/cancel?project_id={project}", {})[0] == 200)
                req = urllib.request.Request(base + f"/api/projects/{project}/pause", method="PUT",
                      data=json.dumps({"paused": True}).encode(), headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
                with opener.open(req, timeout=2) as paused:
                    check("project pause persisted through API", paused.status == 200 and json.load(paused)["paused"])
                status, body = request(f'/api/knowledge?project_id={project}', {'title':'HTTP KNOWLEDGE TEST','content':'smoke knowledge TEST FIXTURE ONLY','source_label':'Supplied HTTP test text'})
                knowledge = json.loads(body)
                check('knowledge ingestion persists candidate', status == 200 and knowledge['status'] == 'candidate')
                status, body = request(f'/api/knowledge/search?project_id={project}&q=smoke')
                check('unverified knowledge excluded from retrieval', status == 200 and json.loads(body) == [])
                status, body = request(f"/api/knowledge/{knowledge['id']}/review?project_id={project}", {'version_id':knowledge['version_id'],'decision':'confirm','attestation':'OWNER HTTP TEST FIXTURE reviewed supplied text'})
                check('owner confirms exact knowledge version', status == 200 and json.loads(body)['status'] == 'confirmed')
                status, body = request(f'/api/knowledge/search?project_id={project}&q=smoke')
                check('confirmed source retrieval retains honest provenance', status == 200 and json.loads(body)[0]['source_status'] == 'provided_not_fetched')
                status, body = request(f'/api/system-checks?project_id={project}', {})
                system_report = json.loads(body)
                check('runtime auditor returns actual scoped checks', status == 200 and system_report['project_id'] == project and system_report['mode'] == 'deterministic_read_only' and bool(system_report['checks']))
                status, body = request(f'/api/system-checks?project_id={project}')
                check('runtime auditor report persists through HTTP', status == 200 and json.loads(body)[0]['id'] == system_report['id'])
                req = urllib.request.Request(base + f'/api/research/settings?project_id={project}',method='PUT',
                    data=json.dumps({'hosts':['example.org'],'enabled':True,'attestation':'OWNER HTTP TEST FIXTURE public domain'}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                with opener.open(req,timeout=2) as configured:
                    check('public crawl policy persists through owner API', configured.status == 200 and json.load(configured)['enabled'])
                status, body = request(f'/api/research/runs?project_id={project}',{'urls':['https://example.org/']})
                check('paused project prevents public crawl', status == 409)
                req = urllib.request.Request(base + f'/api/projects/{project}/pause',method='PUT',
                    data=json.dumps({'paused':False}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
                with opener.open(req,timeout=2):pass
                status, body = request(f'/api/research/runs?project_id={project}',{'urls':['https://outside.example.net/']})
                check('outside domain cannot dispatch public HTTP', status == 422)
                status, body = request(f'/api/chat?project_id={project}')
                check('chat history endpoint returns scoped empty list', status == 200 and json.loads(body) == [])
                status, body = request(f'/api/chat?project_id={project}', {'message': 'HTTP CHAT SMOKE TEST'})
                check('chat missing model credentials returns HTTP 503', status == 503)
                status, body = request(f'/api/coding/settings?project_id={project}')
                check('coding is explicitly disabled by default', status == 200 and not json.loads(body)['enabled'])
                status, body = request(f'/api/coding/tasks?project_id={project}')
                check('coding list has no fabricated runs', status == 200 and json.loads(body) == [])
                status, body = request(f'/api/ai-connections?project_id={project}')
                check('project AI settings preserve missing legacy configuration',
                      status == 200 and json.loads(body)['mode'] == 'legacy' and json.loads(body)['status'] == 'blocked')
                status, _ = request(f'/api/ai-connections/oauth/start?project_id={project}', {}, authenticated=False)
                check('OAuth start requires owner authentication', status == 401)
                status, body = request('/api/manager/workflows', {'project_id': project, 'request': 'Thiết kế thumbnail'},
                                       extra_headers={'Idempotency-Key': 'http-smoke-workflow'})
                check('Manager atomically persists plan and queues a real job',
                      status == 202 and json.loads(body)['task_status'] == 'queued')
                workflow_task = json.loads(body)['task_id']
                status, body = request(f'/api/worker/run-once?project_id={project}', {})
                check('Worker reports unavailable Design route as blocked', status == 200 and json.loads(body)['status'] == 'blocked')
                status, body = request(f'/api/tasks/{workflow_task}?project_id={project}')
                detail = json.loads(body)
                check('Design brief and unavailable reason are persisted',
                      status == 200 and detail['workflow']['results']['design']['reason'] == 'image_adapter_unavailable')
                check('Workflow execution checkpoint is visible through HTTP',
                      detail['workflow']['steps'] == [{'role': 'design', 'state': 'blocked', 'attempts': 1}])
                status, body = request(f'/api/local-bridge?project_id={project}')
                check('Local Bridge is stopped without credentials', status == 200 and json.loads(body)['mode'] == 'stopped'
                      and not json.loads(body)['credential_configured'])
                status, _ = request(f'/api/local-bridge/poll?project_id={project}', {}, authenticated=False)
                check('Issue poll requires workspace authorization', status == 401)
                callback_fixture = 'HTTP-SMOKE-FIXTURE-OAUTH-CODE'
                status, body = request('/api/ai-connections/oauth/callback?code=' + callback_fixture + '&state=invalid',
                                       authenticated=False)
                check('OAuth callback scrubs query and redirects to neutral result', status == 200 and callback_fixture.encode() not in body)
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
            log.seek(0)
            check('actual Uvicorn access logs exclude OAuth callback code', callback_fixture.encode() not in log.read())
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(), "scope": "Actual Uvicorn and HTTP; isolated test database; no live AI call",
              "passed": len(checks), "checks": checks}
    destination = ROOT / "docs/reports" / ("postgres-http-smoke.json" if postgres_url else "http-smoke.json")
    if postgres_url:
        report['backend'] = 'postgresql'
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"PASS: {len(checks)} real HTTP smoke checks; server stopped")


if __name__ == "__main__":
    main()
