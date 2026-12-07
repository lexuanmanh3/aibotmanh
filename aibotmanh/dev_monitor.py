"""Hourly, read-only observations in the existing controller process."""

import http.client
import json
import time
from urllib.request import ProxyHandler, build_opener

from aibotmanh import dev_reports
from aibotmanh.dev_control_state import ControlError
from aibotmanh.providers import NoRedirect


INTERVAL = 3600
FRESH_AUDIT_SECONDS = 600
PENDING_CI = {'queued', 'in_progress', 'requested', 'waiting', 'pending'}
FAILED_CI = {'failure', 'cancelled', 'timed_out', 'action_required', 'stale', 'startup_failure'}
JOB_STATES = {'queued', 'retry_wait', 'running', 'blocked', 'cancelled', 'succeeded', 'failed'}


def claim(state, project, now):
    with state.db() as db:
        return bool(db.execute('''INSERT INTO ops_watch(project_id,last_attempt) VALUES(?,?)
            ON CONFLICT(project_id) DO UPDATE SET last_attempt=excluded.last_attempt
            WHERE excluded.last_attempt>=ops_watch.last_attempt+?''', (project, now, INTERVAL)).rowcount)


def ready(port):
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(f'http://127.0.0.1:{port}/ready', timeout=3) as response:
            raw = response.read(1025)
        return len(raw) <= 1024 and json.loads(raw) == {'status': 'ready'}
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        return False


def github_ci(github_read, sha):
    runs = github_read('/actions/workflows/ci.yml/runs?branch=main&head_sha=' + sha + '&event=push&per_page=10')
    rows = runs.get('workflow_runs') if isinstance(runs, dict) else None
    if not isinstance(rows, list):
        return 'BLOCKED', None
    exact = [run for run in rows if isinstance(run, dict)
             and run.get('head_sha') == sha and run.get('head_branch') == 'main'
             and run.get('event') == 'push' and type(run.get('id')) is int and run['id'] > 0]
    latest = max(exact, key=lambda run: run['id'], default={})
    if not latest:
        return 'SKIP', None
    status, result, path, run_id = (latest.get(key) for key in ('status', 'conclusion', 'path', 'id'))
    if not isinstance(path, str) or path not in dev_reports.MAIN_WORKFLOW_PATHS or not isinstance(status, str):
        return 'BLOCKED', run_id
    if status in PENDING_CI:
        return 'SKIP', run_id
    if status != 'completed' or not isinstance(result, str):
        return 'BLOCKED', run_id
    if result in FAILED_CI:
        return 'FAIL', run_id
    return {'success': 'PASS', 'neutral': 'SKIP', 'skipped': 'SKIP'}.get(result, 'BLOCKED'), run_id


def integration(setting, permission, credential):
    if not isinstance(setting, dict) or type(setting.get(permission)) is not bool:
        return 'BLOCKED'
    if not setting[permission]:
        return 'SKIP'
    return 'PASS' if setting.get(credential) is True else 'BLOCKED'


def sample(state, project, port, api, official_main, github_read, now):
    checks = {}

    def settings(path):
        try:
            return api(port, path, timeout=3)
        except (ControlError, http.client.HTTPException):
            return None

    checks['api_db_readiness'] = 'PASS' if ready(port) else 'FAIL'
    scope = f'?project_id={project}'
    reports = settings('system-checks' + scope + '&limit=1&current_runtime=true')
    audit = reports[0] if isinstance(reports, list) and reports and isinstance(reports[0], dict) else {}
    stamp = audit.get('created_at')
    checks['security_auditor'] = checks['worker_leases'] = 'SKIP' if isinstance(reports, list) else 'BLOCKED'
    audit_findings = {}
    if type(stamp) in (int, float) and 0 <= now - stamp <= FRESH_AUDIT_SECONDS:
        details = audit.get('report')
        findings = details.get('checks') if isinstance(details, dict) else None
        if isinstance(findings, list):
            audit_findings = {row['code']: row for row in findings if isinstance(row, dict) and isinstance(row.get('code'), str)}
        severity = audit.get('status')
        checks['security_auditor'] = ('SKIP' if severity == 'running' else
                                      'PASS' if severity == 'ok' and audit_findings else
                                      'FAIL' if severity == 'attention' and audit_findings else 'BLOCKED')
        worker_faults = {'expired_worker_leases', 'worker_task_fence_mismatch', 'stalled_synchronous_runs'}
        if worker_faults <= audit_findings.keys():
            lease_status = [audit_findings[code].get('status') for code in worker_faults]
            if any(value in ('error', 'warning') for value in lease_status):
                checks['worker_leases'] = 'FAIL'
            elif all(value == 'passed' for value in lease_status):
                checks['worker_leases'] = 'PASS'
    queue = settings('jobs' + scope + '&limit=10')
    checks['queue'] = 'BLOCKED'
    if isinstance(queue, list) and all(isinstance(job, dict) and isinstance(job.get('status'), str)
                                      and job['status'] in JOB_STATES for job in queue):
        blocked = audit_findings.get('blocked_jobs', {}).get('status')
        checks['queue'] = 'PASS' if blocked == 'passed' or len(queue) < 10 else 'SKIP'
        if blocked == 'warning' or any(job['status'] == 'blocked' for job in queue):
            checks['queue'] = 'BLOCKED'
    mcp = settings('mcp/settings' + scope)
    gateway = settings('openclaw/settings' + scope)
    checks['mcp_configuration'] = integration(mcp, 'permission_enabled', 'configured')
    checks['openclaw_configuration'] = integration(gateway, 'enabled', 'token_configured')
    telegram = state.status()['telegram']
    last_poll = telegram.get('last_poll_at')
    phase = telegram.get('state')
    checks['telegram'] = 'SKIP'
    if telegram.get('paired') and phase not in {'starting', 'disabled'}:
        checks['telegram'] = ('PASS' if type(last_poll) in (int, float) and abs(now - last_poll) < 90
                              and phase == 'polling' else 'BLOCKED')
    sha = ci_run = None
    try:
        sha = official_main()
        checks['main_ci'], ci_run = github_ci(github_read, sha)
    except (ControlError, AttributeError, TypeError):
        checks['main_ci'] = 'BLOCKED'
    return {'project_id': project, 'at': now, 'sha': sha, 'ci_run': ci_run, 'checks': checks}


def tick(state, project, port, api, official_main, github_read):
    now = time.time()
    if not claim(state, project, now):
        return False
    with state.db() as db:
        previous = json.loads(db.execute('SELECT report_json FROM ops_watch WHERE project_id=?', (project,)).fetchone()[0])
    report = sample(state, project, port, api, official_main, github_read, now)
    report['last_known_sha'] = report['sha'] or previous.get('last_known_sha') or previous.get('sha')
    with state.db() as db:
        db.execute('UPDATE ops_watch SET report_json=? WHERE project_id=? AND last_attempt=?',
                   (json.dumps(report), project, now))
    if report['last_known_sha'] and state.status()['telegram']['paired']:
        outcomes = report['checks'].values()
        try:
            if not report['sha']:
                dev_reports.enqueue(state, 'OP01', report['last_known_sha'], 'blocked', 'github_unavailable', None)
            elif 'FAIL' in outcomes:
                dev_reports.enqueue(state, 'OP01', report['sha'], 'failed', 'monitor_failed', None)
            elif 'BLOCKED' in outcomes:
                dev_reports.enqueue(state, 'OP01', report['sha'], 'blocked', 'monitor_blocked', None)
        except ControlError:
            pass  # Pairing may change before an alert is recorded.
    return True
