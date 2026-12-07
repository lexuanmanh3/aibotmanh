"""Standalone controller orchestration. All external write paths are explicit."""

import http.client
import io
import json
import logging
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, ProxyHandler, Request

from fastapi import HTTPException
from aibotmanh import dev_monitor
from aibotmanh.coding_contract import CONTROLLER_LABEL, controller_issue_keys, request_data
from aibotmanh.dev_campaign import MAX_ISSUES, MAX_PAGES, TASK_ID, available_tasks, dependencies_done, read_checklist
from aibotmanh.dev_local_codex import CodexInterrupted, CodexQuota, propose as propose_local
from aibotmanh.dev_control_state import CHATGPT_RUNNERS, ControlError, REPOSITORY, controller_lock, digest
from aibotmanh.dev_reports import deliver as deliver_progress
from aibotmanh.dev_telegram import TelegramError, deliver_notice, handle_update, job_line, verify_connection
from aibotmanh.oauth_http import json_response, request as https_request
from aibotmanh.providers import NoRedirect, ProviderError
from aibotmanh.sensitive import reject_secrets


OWNER_GITHUB_ID = 121114933
CODING_LABEL = CONTROLLER_LABEL
RESERVED_LABELS = {'aibotmanh-ready', 'codex', 'codex-in-progress', 'github-automation', 'automation-in-progress'}
# The master issue reserves these numbers for supervision, and the specific #5/#6 fixes are on main.
SUPERVISED_OR_LANDED_ISSUES = {5, 6, 7}
SHA = r'[a-f0-9]{40}'
APP_TOKEN_ENV = 'AIBOTMANH_DEV_APP_TOKEN'
VERIFY_STEPS = (
    ('repository', ('scripts/check_repository.py',)),
    ('regression', ('-m', 'unittest', 'discover', '-s', 'tests')),
    ('http', ('scripts/smoke_http.py',)),
)
REMOTE_INTERVAL = 180
INTAKE_INTERVAL = 600
AUDIT_INTERVAL = 120
AUDIT_FRESHNESS = 300
ISSUE_PAGE_SIZE = 25
GITHUB_HEADERS = {'Accept': 'application/vnd.github+json', 'User-Agent': 'AIBotManh-Dev-Controller',
                  'X-GitHub-Api-Version': '2022-11-28'}
PR_URL = r'https://github\.com/' + re.escape(REPOSITORY) + r'/pull/([1-9][0-9]{0,9})'
AUDIT_FINDINGS = {
    'stored_sensitive_content': 'Bản ghi có dấu hiệu chứa dữ liệu nhạy cảm',
    'snapshot_hash_mismatch': 'Nội dung đã lưu lệch mã kiểm tra',
    'schema_version_mismatch': 'Sai phiên bản cơ sở dữ liệu',
    'model_not_configured': 'Model của dự án chưa sẵn sàng trong runtime này',
    'worker_task_fence_mismatch': 'Job và task không khớp quyền xử lý',
    'blocked_jobs': 'Job runtime bị chặn',
    'coding_dispatch_requires_reconciliation': 'Lượt coding cần đối soát',
    'unknown_model_usage': 'Lượt model chưa rõ mức sử dụng',
    'budget_at_or_over_limit': 'Đã chạm giới hạn ngân sách',
    'content_scan_incomplete': 'Chưa quét hết phạm vi báo cáo',
    'database_check_incomplete': 'Chưa kiểm xong cơ sở dữ liệu',
}
LOG = logging.getLogger(__name__)


class IneligibleIssue(ControlError):
    pass


def git(root, *args):
    process = subprocess.run(['git', '-C', str(root), *args], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=False,
                             env={'PATH': os.defpath, 'GIT_CONFIG_NOSYSTEM': '1',
                                  'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_TERMINAL_PROMPT': '0'})
    if process.returncode or len(process.stdout) > 25_000_000:
        raise ControlError('Không kiểm tra được bản Git của repository.')
    return process.stdout


def repository_sha(root):
    top = Path(os.fsdecode(git(root, 'rev-parse', '--show-toplevel').strip())).resolve()
    if root.resolve() != top:
        raise ControlError('Chạy controller từ repository AIBotManh đã cấu hình.')
    sha = git(root, 'rev-parse', 'HEAD').decode('ascii').strip()
    if not re.fullmatch(SHA, sha):
        raise ControlError('Git HEAD không hợp lệ.')
    return sha


def _verification_process(args, cwd, env, stop, timeout, pulse):
    with subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True) as child:
        deadline = time.monotonic() + timeout
        next_beat = 0
        try:
            while child.poll() is None:
                if time.monotonic() >= next_beat:
                    pulse()
                    next_beat = time.monotonic() + 1
                if stop() or time.monotonic() >= deadline:
                    return 'stopped' if stop() else 'timeout'
                time.sleep(0.15)
            return 'pass' if child.returncode == 0 else 'fail'
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait(timeout=5)


def verify(root, state, job, stop):
    if repository_sha(root) != job['base_sha']:
        return 'stale', 'local_head_changed'
    if git(root, 'status', '--porcelain'):
        return 'blocked', 'local_worktree_dirty'
    if github_read('/branches/main').get('commit', {}).get('sha') != job['base_sha']:
        return 'blocked', 'baseline_is_not_official_main'
    with tempfile.TemporaryDirectory(prefix='verify-', dir=state.directory) as temporary:
        snapshot = Path(temporary)
        archive = git(root, 'archive', '--format=tar', job['base_sha'])
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            members = bundle.getmembers()
            if any(not (member.isfile() or member.isdir()) for member in members):
                return 'blocked', 'snapshot_contains_links_or_special_files'
            bundle.extractall(snapshot, filter='data')
        git(snapshot, 'init', '--quiet')
        # The source scan uses ordinary git ignore rules and excludes its transient reports.
        env = {'PATH': os.defpath, 'HOME': temporary, 'TMPDIR': temporary,
               'PYTHONIOENCODING': 'utf-8', 'PYTHONDONTWRITEBYTECODE': '1',
               'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1'}
        for name, args in VERIFY_STEPS:
            result = _verification_process([sys.executable, *args], snapshot, env, stop, 180, state.beat)
            if result != 'pass':
                return ('interrupted' if result == 'stopped' else 'failed'), name + '_' + result
    if repository_sha(root) != job['base_sha']:
        return 'stale', 'local_head_changed_during_checks'
    return 'verified', 'repository_scan_regression_http_pass'


def github_read(path):
    try:
        return json_response('https://api.github.com/repos/' + REPOSITORY + path, GITHUB_HEADERS,
                             timeout=10, limit=1000000)
    except ProviderError:
        raise ControlError('Không đọc được GitHub repository chính thức.') from None


def issue_version(item, issue):
    labels = item.get('labels') if isinstance(item, dict) else None
    names = {label['name'].casefold() for label in labels if isinstance(label, dict) and
             isinstance(label.get('name'), str)} if isinstance(labels, list) else set()
    author = item.get('user') if isinstance(item, dict) else None
    title = item.get('title', '') if isinstance(item, dict) else ''
    if (not isinstance(labels, list) or not isinstance(author, dict) or not isinstance(title, str)
            or type(issue) is not int or not 1 <= issue <= 2**31 - 1 or item.get('number') != issue
            or item.get('state') != 'open' or 'pull_request' in item
            or author.get('id') != OWNER_GITHUB_ID or item.get('assignee') is not None or item.get('assignees')
            or item.get('comments') != 0 or re.search(r'\[(?:master|codex|github automation)\]', title, re.I)
            or names & RESERVED_LABELS or CODING_LABEL not in names):
        raise IneligibleIssue('Issue cần owner tạo, mở, chưa được nhận và có nhãn controller riêng.')
    return digest([item.get('title'), item.get('body'), item.get('updated_at')])


def qualified_issue(issue):
    if type(issue) is not int or not 1 <= issue <= 2**31 - 1:
        raise ControlError('Issue number không hợp lệ.')
    return issue_version(github_read('/issues/' + str(issue)), issue)


def validated_scope(sha, project, version, instruction, paths):
    if type(project) is not int or not 1 <= project <= 2**63 - 1:
        raise ControlError('Project ID không hợp lệ.')
    try:
        request_data({'request_id': '0' * 32, 'base_sha': sha, 'instruction': instruction, 'paths': paths})
        instruction.encode('utf-8')
        reject_secrets(instruction + '\n' + '\n'.join(paths))
    except (ValueError, HTTPException):
        raise ControlError('Nội dung hoặc đường dẫn nằm ngoài phạm vi Coding Agent.') from None
    return {'project_id': project, 'issue_version': version, 'instruction': instruction, 'paths': paths}


def coding_scope(root, project, issue, instruction, paths):
    sha = repository_sha(root)
    return sha, validated_scope(sha, project, qualified_issue(issue), instruction, paths)


def issue_page(page):
    path = (f'/issues?state=open&labels={CODING_LABEL}&sort=created&direction=asc'
            f'&per_page={ISSUE_PAGE_SIZE}&page={page}')
    try:
        with https_request('https://api.github.com/repos/' + REPOSITORY + path, GITHUB_HEADERS, timeout=10) as response:
            raw = response.read(1_000_001)
            more = 'rel="next"' in response.headers.get('Link', '')
        if len(raw) <= 1_000_000:
            items = json.loads(raw)
            if isinstance(items, list) and len(items) <= ISSUE_PAGE_SIZE:
                return items, more
    except (ProviderError, ValueError, RecursionError):
        pass
    raise ControlError('Không đọc được danh sách Issue GitHub.')


def official_main():
    sha = github_read('/branches/main').get('commit', {}).get('sha')
    if not isinstance(sha, str) or not re.fullmatch(SHA, sha):
        raise ControlError('Không xác minh được SHA GitHub main.')
    return sha


def issue_scope(item, project, sha, *, campaign=False):
    number = item['number']
    if number in SUPERVISED_OR_LANDED_ISSUES:
        raise IneligibleIssue('Issue điều phối hoặc bản sửa đã lên main không được tự nhận lại.')
    version = issue_version(item, number)
    body = item.get('body')
    if not isinstance(body, str) or len(body) > 20000:
        raise ValueError()
    spec = json.loads(body)
    keys = {'project_id', 'instruction', 'paths'} | ({'task_id', 'depends_on'} if campaign else set())
    if (not isinstance(spec, dict) or set(spec) != keys
            or type(spec['project_id']) is not int or spec['project_id'] != project):
        raise ValueError()
    scope = validated_scope(sha, project, version, spec['instruction'], spec['paths'])
    if campaign:
        task, dependencies = spec['task_id'], spec['depends_on']
        if (not isinstance(task, str) or not re.fullmatch(TASK_ID, task) or not isinstance(dependencies, list)
                or len(dependencies) > 8 or any(not isinstance(code, str) or not re.fullmatch(TASK_ID, code)
                                                or code == task for code in dependencies)):
            raise ValueError()
        scope.update(task_id=task, depends_on=dependencies)
    return {**scope, 'github_intake': True}


def propose_campaign(state, project, *, automatic=False):
    sha = official_main()
    checklist = read_checklist(github_read, sha)
    available = available_tasks(checklist)
    options = {}
    for page in range(1, MAX_PAGES + 1):
        items, more = issue_page(page)
        for item in items:
            if not isinstance(item, dict) or type(item.get('number')) is not int or state.known_issue(item['number']):
                continue
            try:
                scope = issue_scope(item, project, sha, campaign=True)
            except (ControlError, ValueError, RecursionError):
                continue
            task = scope['task_id']
            if task in available and not state.known_master_task(task):
                scope['checklist_version'] = available[task]
                options.setdefault(task, []).append({'number': item['number'], 'scope': scope})
        if not more:
            break
    else:
        raise ControlError('Có quá nhiều Issue mang nhãn để kiểm tra trùng nhiệm vụ.')
    issues = [options[task][0] for task in available if len(options.get(task, [])) == 1][:MAX_ISSUES]
    if not issues:
        if automatic:
            return None
        raise ControlError('Chưa có Issue mới khớp nhiệm vụ mở trong MASTER_TASKS và phạm vi controller.')
    return state.queue('campaign', sha, {'project_id': project, 'issues': issues,
                                        'destination': 'bot/coding-* Draft PR into main',
                                        'base_policy': 'revalidate_each_exact_official_main'}, intake=automatic)


def campaign_scope_current(scope, checklist):
    return (available_tasks(checklist).get(scope['task_id']) == scope['checklist_version']
            and dependencies_done(checklist, scope['depends_on']))


def advance_campaign(state, port, campaign):
    spec = json.loads(campaign['scope'])
    sha = official_main()
    checklist = read_checklist(github_read, sha)
    if all(checked for _, checked, _ in checklist):
        runs = github_read(f'/actions/workflows/ci.yml/runs?branch=main&head_sha={sha}&event=push&per_page=10')
        exact = [run for run in runs.get('workflow_runs', []) if isinstance(run, dict)
                 and run.get('head_sha') == sha and run.get('head_branch') == 'main'
                 and run.get('event') == 'push' and type(run.get('id')) is int]
        latest = max(exact, key=lambda run: run['id'], default={})
        if latest.get('status') == 'completed' and latest.get('conclusion') == 'success' and official_main() == sha:
            state.seal_campaign(campaign, True, 'checklist_complete_main_ci_pass:' + sha)
        else:
            state.intake_result('Checklist đã đánh dấu xong, đang chờ CI main đúng SHA')
        return
    if campaign['state'] != 'campaign_active':
        return
    missing_dependency = False
    available = available_tasks(checklist)
    for entry in spec['issues']:
        number, scope = entry['number'], entry['scope']
        if (number in SUPERVISED_OR_LANDED_ISSUES or state.known_issue(number) or state.known_master_task(scope['task_id'])
                or available.get(scope['task_id']) != scope['checklist_version']):
            continue
        if not dependencies_done(checklist, scope['depends_on']):
            missing_dependency = True
            continue
        try:
            if qualified_issue(number) != scope['issue_version']:
                continue
        except IneligibleIssue:
            continue
        try:
            settings = _local_api(port, f"coding/settings?project_id={spec['project_id']}", timeout=3)
        except ControlError:
            state.intake_result('Đợt coding đang chờ API local')
            return
        if not isinstance(settings, dict) or settings.get('enabled') is not True or settings.get('credential_configured') is not True:
            state.intake_result('Đợt coding đang chờ bật Coding Agent và credential GitHub')
            return
        state.queue('coding', sha, scope, issue=number, intake=True, campaign_id=campaign['id'])
        state.intake_result(f'Đợt đã nhận Issue #{number}')
        return
    if missing_dependency:
        state.intake_result('Đợt đang chờ nghiệm thu nhiệm vụ phụ thuộc trong MASTER_TASKS')
    else:
        state.seal_campaign(campaign, False, 'campaign_exhausted_checklist_open')


def discover_issue(state, project, page):
    items, more = issue_page(page)
    invalid = False
    for item in items:
        if not isinstance(item, dict) or type(item.get('number')) is not int or state.known_issue(item['number']):
            continue
        number = item['number']
        try:
            scope = issue_scope(item, project, '0' * 40)
        except (ControlError, ValueError, RecursionError):
            invalid = True
            continue
        state.queue('coding', official_main(), scope, issue=number, intake=True)
        state.intake_result(f'Issue #{number} đã vào hàng đợi', next_page=1)
        return
    state.intake_result('Có Issue sai phạm vi hoặc định dạng' if invalid else 'Chưa có Issue mới phù hợp',
                        next_page=page + 1 if more else 1)


def _local_api(port, path, *, payload=None, key=None, timeout=52):
    token = os.getenv(APP_TOKEN_ENV, '')
    if len(token) < 32 or '\n' in token or '\r' in token:
        raise ControlError('Chưa cấu hình token owner của AIBotManh API cho controller.')
    if type(port) is not int or not 1 <= port <= 65535:
        raise ControlError('Cổng API local không hợp lệ.')
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
    if key:
        headers['Idempotency-Key'] = key
    request = Request(f'http://127.0.0.1:{port}/api/' + path,
                      headers=headers, data=None if payload is None else json.dumps(payload).encode())
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as reply:
            raw = reply.read(512001)
        if len(raw) > 512000:
            raise ValueError()
        return json.loads(raw)
    except HTTPError as error:
        status = error.code
        error.close()
        raise ControlError('local_api_http_' + str(status)) from None
    except (ValueError, RecursionError, URLError, OSError, http.client.HTTPException):
        raise ControlError('local_api_response_unknown') from None


def submit_coding(root, port, job, state, quit_flag=None):
    scope = json.loads(job['scope'])
    if scope.get('github_intake') and job['issue'] in SUPERVISED_OR_LANDED_ISSUES:
        return 'stale', 'issue_supervised_or_landed'
    if not scope.get('github_intake') and repository_sha(root) != job['base_sha']:
        return 'stale', 'local_head_changed'
    try:
        issue_is_current = qualified_issue(job['issue']) == scope['issue_version']
    except IneligibleIssue:
        issue_is_current = False
    if not issue_is_current:
        return 'stale', 'github_issue_changed'
    branch = github_read('/branches/main')
    if branch.get('commit', {}).get('sha') != job['base_sha']:
        return 'stale', 'github_main_changed'
    if scope.get('task_id') and not campaign_scope_current(scope, read_checklist(github_read, job['base_sha'])):
        return 'stale', 'master_task_or_dependency_changed'
    project = scope['project_id']
    try:
        latest = _local_api(port, f'coding/tasks?project_id={project}&limit=100')
    except ControlError:
        return 'blocked', 'coding_api_unavailable'
    if not isinstance(latest, list) or any(not isinstance(run, dict) or run.get('status') in {
        'preparing', 'dispatching', 'dispatched', 'dispatch_unknown', 'queued', 'in_progress',
        'waiting', 'pending', 'requested',
    } for run in latest):
        return 'blocked', 'another_coding_worker_active'
    if state.control()['mode'] != 'running' or state.stop_requested(job) or time.time() >= job['expires_at']:
        return 'interrupted', 'paused_before_dispatch'
    payload = {'instruction': scope['instruction'], 'paths': scope['paths'], 'expected_base': job['base_sha']}
    runner = job.get('runner')
    keys = controller_issue_keys(job['issue'])
    key = keys[0]
    if runner in CHATGPT_RUNNERS:
        last_beat = time.monotonic()

        def stop():
            nonlocal last_beat
            if time.monotonic() - last_beat >= 1:
                state.beat()
                last_beat = time.monotonic()
            return ((quit_flag is not None and quit_flag.is_set()) or state.control()['mode'] != 'running'
                    or state.stop_requested(job) or time.time() >= job['expires_at'])

        payload['local_result'] = propose_local(root, state.directory, job, scope, stop, git=git)
        if stop():
            return 'interrupted', 'paused_before_dispatch'
        if qualified_issue(job['issue']) != scope['issue_version'] or official_main() != job['base_sha']:
            return 'stale', 'issue_or_main_changed_after_local_proposal'
        if stop() or not state.mark_local_dispatch(job):
            return 'interrupted', 'paused_before_dispatch'
        key = keys[2 if runner == 'chatgpt-retry' else 1]
    try:
        receipt = _local_api(port, f'coding/tasks?project_id={project}', payload=payload, key=key)
    except ControlError as error:
        reason = str(error)
        if reason == 'local_api_response_unknown' or reason.startswith('local_api_http_5'):
            return 'dispatch_unknown', 'coding_dispatch_outcome_unknown'
        return 'blocked', 'coding_api_rejected'
    run_id = receipt.get('id') if isinstance(receipt, dict) else None
    if not isinstance(run_id, str) or not re.fullmatch(r'[a-f0-9]{32}', run_id):
        return 'dispatch_unknown', 'coding_receipt_missing'
    if receipt.get('status') in {'dispatched', 'dispatching', 'dispatch_unknown'}:
        return 'remote_pending', run_id
    return 'blocked', 'coding_pipeline_blocked'


def reconcile(state, port, job):
    scope = json.loads(job['scope'])
    if job['state'] == 'dispatch_unknown' and not job['remote_run_id']:
        runner = job.get('runner')
        local = '&local=true' if runner in CHATGPT_RUNNERS else ''
        if runner == 'chatgpt-retry':
            local += '&retry=true'
        receipt = _local_api(port, f"coding/controller-issues/{job['issue']}?project_id={scope['project_id']}{local}")
        if not isinstance(receipt, dict) or receipt.get('status') in {'preparing', 'dispatching'}:
            return
        if receipt.get('status') in {'blocked', 'blocked_ref_changed'}:
            state.remote_transition(job, 'blocked', 'recovered_pre_dispatch_failure')
            return
        run_id = receipt.get('id')
        if (isinstance(run_id, str) and re.fullmatch(r'[a-f0-9]{32}', run_id)
                and receipt.get('base_sha') == job['base_sha'] and receipt.get('instruction') == scope['instruction']
                and receipt.get('paths') == scope['paths']):
            state.remote_transition(job, 'remote_pending', run_id)
        return
    run_id = job['remote_run_id']
    run = _local_api(port, f"coding/tasks/{run_id}/refresh?project_id={scope['project_id']}", payload={})
    if not isinstance(run, dict) or run.get('id') != run_id or run.get('base_sha') != job['base_sha']:
        state.remote_transition(job, 'blocked', 'remote_receipt_scope_mismatch')
        return
    status = run.get('status')
    if status in {'queued', 'in_progress', 'waiting', 'pending', 'requested', 'dispatch_unknown', 'dispatched', 'dispatching'}:
        if job['state'] != 'dispatch_unknown' and time.time() - job['claimed_at'] > 3600:
            state.remote_transition(job, 'dispatch_unknown', 'remote_observation_timeout')
        return
    if status not in {'draft_pr_ready', 'pr_open', 'pr_merged'}:
        reason = {'failure': 'coding_workflow_failed', 'cancelled': 'coding_workflow_cancelled',
                  'completed_without_pr': 'coding_workflow_completed_without_pr',
                  'blocked_ref_changed': 'github_main_changed', 'pr_closed': 'candidate_pr_closed'}
        state.remote_transition(job, 'blocked', reason.get(status, 'draft_pr_not_verified'))
        return
    candidate = run.get('remote', {}).get('current_pr_head_sha')
    if not isinstance(candidate, str) or not re.fullmatch(SHA, candidate):
        state.remote_transition(job, 'blocked', 'candidate_sha_not_verified')
        return
    url = run['remote'].get('pull_request_url')
    suffix = ' · ' + url if isinstance(url, str) and re.fullmatch(PR_URL, url) else ''
    runs = github_read(f'/actions/workflows/ci.yml/runs?head_sha={candidate}&per_page=20')
    exact = [item for item in runs.get('workflow_runs', []) if isinstance(item, dict) and item.get('head_sha') == candidate
             and type(item.get('id')) is int]
    dispatched = [item for item in exact if item.get('event') == 'workflow_dispatch'
                  and item.get('display_title') == 'coding-ci:' + run_id
                  and item.get('head_branch') == 'bot/coding-' + run_id]
    if dispatched or scope.get('task_id'):
        exact = dispatched
    else:
        exact = [item for item in exact if item.get('event') == 'pull_request']
    latest = max(exact, key=lambda item: item['id'], default={})
    if latest.get('status') == 'completed' and latest.get('conclusion') == 'success':
        if job['state'] == 'review_required' and not job['evidence'].startswith('candidate_ci_pass:' + candidate):
            state.remote_transition(job, 'blocked', 'candidate_changed_after_ci')
        elif job['state'] == 'review_required' or status == 'pr_merged':
            if owner_approved(url, candidate):
                state.remote_transition(job, 'reviewed', 'candidate_owner_reviewed:' + candidate)
            elif status == 'pr_merged':
                state.remote_transition(job, 'blocked', 'merged_without_verified_owner_review')
        else:
            state.remote_transition(job, 'review_required', 'candidate_ci_pass:' + candidate + suffix)
    elif latest.get('status') == 'action_required' or latest.get('conclusion') == 'action_required':
        evidence = 'github_ci_requires_approval:' + candidate + suffix
        if job['state'] != 'waiting_ci' or job['evidence'] != evidence:
            state.remote_transition(job, 'waiting_ci', evidence)
    elif latest.get('status') == 'completed':
        state.remote_transition(job, 'blocked', 'candidate_ci_failed:' + candidate)
    elif time.time() - job['claimed_at'] > 3600:
        state.remote_transition(job, 'blocked', 'candidate_ci_missing:' + candidate)
    elif not latest and run['remote'].get('workflow_conclusion') in {'failure', 'cancelled'}:
        evidence = 'candidate_ci_dispatch_unconfirmed:' + candidate + suffix
        if job['state'] != 'waiting_ci' or job['evidence'] != evidence:
            state.remote_transition(job, 'waiting_ci', evidence)
    elif job['state'] != 'waiting_ci':
        state.remote_transition(job, 'waiting_ci', run_id)


def owner_approved(url, candidate):
    if not isinstance(url, str) or not (match := re.fullmatch(PR_URL, url)):
        raise ControlError('Không xác định được Draft PR từ receipt.')
    try:
        path = f'https://api.github.com/repos/{REPOSITORY}/pulls/{match[1]}/reviews?per_page=100'
        with https_request(path, GITHUB_HEADERS, timeout=10) as response:
            raw = response.read(500001)
            link = response.headers.get('Link', '')
        # A later review may revoke an earlier approval. Do not qualify a partial list.
        if len(raw) > 500000 or 'rel="next"' in link:
            return False
        reviews = json.loads(raw)
        if not isinstance(reviews, list):
            return False
    except (ProviderError, ValueError, RecursionError):
        raise ControlError('Chưa xác minh được review của owner trên GitHub.') from None
    significant = [review for review in reviews if isinstance(review, dict) and type(review.get('id')) is int
                   and isinstance(review.get('user'), dict) and review['user'].get('id') == OWNER_GITHUB_ID
                   and review.get('state') in {'APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'}]
    latest = max(significant, key=lambda review: review['id'], default={})
    return latest.get('state') == 'APPROVED' and latest.get('commit_id') == candidate


def system_summary(port, project_id, *, refresh=False):
    try:
        reports = _local_api(port, f'system-checks?project_id={project_id}&limit=1&current_runtime=true', timeout=3)
    except ControlError:
        return 'System Auditor: chưa truy cập được runtime local.'
    first = reports[0] if isinstance(reports, list) and reports else None
    created = first.get('created_at') if isinstance(first, dict) else None
    refresh_failed = False
    if refresh and (type(created) not in (int, float) or time.time() - created >= AUDIT_FRESHNESS):
        try:
            current = _local_api(port, f'system-checks?project_id={project_id}', payload={}, timeout=8)
            first = {'status': current['status'], 'report': current}
        except (ControlError, KeyError, TypeError):
            refresh_failed = True
    state = first.get('status') if isinstance(first, dict) else None
    state = state if isinstance(state, str) else None
    labels = {'ok': 'ổn trong phạm vi đã kiểm', 'attention': 'có điểm cần xem',
              'blocked': 'đang bị chặn', 'incomplete': 'chưa đủ dữ liệu'}
    summary = f"System Auditor · dự án {project_id} · " + labels.get(state, 'chưa có báo cáo đã xác minh')
    if refresh_failed:
        summary += ' · chưa làm mới được báo cáo'
    report = first.get('report') if isinstance(first, dict) else None
    checks = report.get('checks') if isinstance(report, dict) else None
    findings = []
    for check in checks if isinstance(checks, list) else []:
        if not isinstance(check, dict) or check.get('status') not in ('warning', 'error', 'unknown'):
            continue
        code, count = check.get('code'), check.get('count')
        if isinstance(code, str) and code in AUDIT_FINDINGS:
            findings.append(AUDIT_FINDINGS[code] + (f' · {count}' if type(count) is int and count >= 0 else ''))
    return '\n'.join([summary, *findings[:5]])


def _worker(root, state, port, quit_flag, *, once, stay_alive=False, github_project=None, refresh_audit=None,
            monitor_project=None):
    last_remote = -REMOTE_INTERVAL
    last_intake = -INTAKE_INTERVAL
    monitor_due = 0
    while not quit_flag.is_set():
        state.beat()
        mode = state.control()['mode']
        if mode == 'stopped' and not stay_alive:
            return
        if time.monotonic() - last_remote >= REMOTE_INTERVAL:
            last_remote = time.monotonic()
            if job := state.remote_job():
                try:
                    reconcile(state, port, job)
                    state.reconcile_error()
                except (ControlError, KeyError, TypeError, AttributeError, ValueError):
                    state.reconcile_error(job['issue'])
                    LOG.warning('Không đối soát được Issue #%s', job['issue'])
        if github_project and time.monotonic() - last_intake >= INTAKE_INTERVAL and (page := state.intake_slot()):
            last_intake = time.monotonic()
            try:
                campaign = state.campaign()
                if (campaign and campaign['state'] in {'campaign_active', 'campaign_exhausted'}
                        and json.loads(campaign['scope'])['project_id'] == github_project):
                    advance_campaign(state, port, campaign)
                if (not campaign or campaign['state'] in {'campaign_exhausted', 'expired', 'rejected'}) and state.control()['mode'] == 'running':
                    if propose_campaign(state, github_project, automatic=True) is None:
                        if not campaign:
                            discover_issue(state, github_project, page)
                        else:
                            state.intake_result('Chưa có phạm vi đợt mới đủ điều kiện')
            except (ControlError, TypeError, AttributeError):
                state.intake_result('Chưa đọc hoặc xác minh được Issue GitHub')
        if refresh_audit:
            refresh_audit()
        if monitor_project and time.monotonic() >= monitor_due:
            completed = state.telegram_phase() != 'starting' and dev_monitor.tick(
                state, monitor_project, port, _local_api, official_main, github_read)
            monitor_due = time.monotonic() + (dev_monitor.INTERVAL if completed else 30)
        if job := state.claim():
            try:
                if job['action'] == 'verify':
                    status, evidence = verify(root, state, job, lambda: quit_flag.is_set() or state.stop_requested(job))
                else:
                    status, evidence = submit_coding(root, port, job, state, quit_flag)
            except CodexQuota:
                state.pause_for_quota(job)
                if once:
                    return
                continue
            except CodexInterrupted:
                status, evidence = 'interrupted', 'paused_before_dispatch'
            except (ControlError, OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError, tarfile.TarError):
                status, evidence = 'blocked', 'controller_operation_failed'
            state.finish(job, status, evidence)
        if once:
            return
        quit_flag.wait(1)


def _telegram_fault(state, error, operation, phase='degraded'):
    if isinstance(error, TelegramError):
        operation, code = error.operation, error.code
    else:
        code = 'telegram_transport'
    previous = state.status()['telegram']
    state.telegram_diagnostic(phase=phase, error=(operation, code))
    if ((previous['error_operation'], previous['error_code']) != (operation, code)
            or not previous['last_error_at'] or time.time() - previous['last_error_at'] > 60):
        LOG.warning('Telegram operation=%s code=%s', operation, code)


def _telegram_tick(bot, state, owner, username, security_summary):
    try:
        updates = bot.updates(state.telegram_offset())
    except ControlError as error:
        conflict = isinstance(error, TelegramError) and error.code == 'http_409'
        if conflict:
            try:
                verify_connection(bot, owner['bot_id'])
            except ControlError as cause:
                _telegram_fault(state, cause, 'getWebhookInfo', phase='blocked')
                return False
        _telegram_fault(state, error, 'getUpdates', phase='blocked' if conflict else 'degraded')
        return False
    state.telegram_diagnostic(phase='polling', polled=True)
    for update in updates:
        try:
            handle_update(bot, state, update, username=username, security_summary=security_summary)
        except ControlError as error:
            _telegram_fault(state, error, 'sendMessage')
    stopped = state.control()['mode'] == 'stopped'
    healthy = True
    try:
        if not stopped:
            deliver_notice(bot, state, owner['owner_chat'])
        if report := state.pending_report(stopped=stopped):
            bot.send(owner['owner_chat'], job_line(report))
            state.mark_reported(report)
    except ControlError as error:
        _telegram_fault(state, error, 'sendMessage')
        healthy = False
    try:
        deliver_progress(bot, state, owner)
    except ControlError as error:
        _telegram_fault(state, error, 'sendMessage')
        healthy = False
    return healthy


def run(root, state, bot=None, *, port=8000, once=False, audit_project=None, token_source=None, github_project=None):
    with controller_lock(state):
        state.recover()
        quit_flag = threading.Event()
        if once:
            _worker(root, state, port, quit_flag, once=True)
            return
        owner = state.control()
        username = None
        if bot is not None:
            if not owner['bot_id'] or not owner['owner_user'] or not owner['owner_chat']:
                raise ControlError('Chạy setup-telegram để liên kết owner lần đầu.')
            state.telegram_diagnostic(phase='starting', token_source=token_source)
            try:
                _, username = verify_connection(bot, owner['bot_id'])
            except ControlError as error:
                _telegram_fault(state, error, 'getMe', phase='blocked')
                raise
        else:
            state.telegram_diagnostic(phase='disabled')
        failed = threading.Event()
        audit = 'System Auditor: đang chờ đọc báo cáo runtime.'
        last_audit = -AUDIT_INTERVAL

        def refresh_audit():
            nonlocal audit, last_audit
            if time.monotonic() - last_audit >= AUDIT_INTERVAL:
                last_audit = time.monotonic()
                audit = system_summary(port, audit_project, refresh=True)

        def work():
            try:
                _worker(root, state, port, quit_flag, once=False, stay_alive=bot is not None,
                        github_project=github_project, refresh_audit=refresh_audit if audit_project else None,
                        monitor_project=audit_project if audit_project == github_project else None)
            except Exception:
                failed.set()

        worker = threading.Thread(target=work)
        worker.start()
        try:
            while worker.is_alive():
                owner = state.control()
                if bot is None:
                    quit_flag.wait(1)
                    continue
                summary = (lambda: audit) if audit_project else None
                if not _telegram_tick(bot, state, owner, username, summary):
                    quit_flag.wait(5)
        finally:
            quit_flag.set()
            worker.join()
            if bot is not None:
                state.telegram_diagnostic(phase='offline')
        if failed.is_set():
            raise ControlError('Luồng xử lý controller gặp lỗi. Khởi động lại để đối soát trạng thái.')


def runner_availability():
    # Local presence is a diagnostic only. Candidate execution is delegated to the isolated workflow.
    return {name: bool(shutil.which(name)) for name in ('codex', 'agy', 'launchctl')}
