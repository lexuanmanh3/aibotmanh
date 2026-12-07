"""Operator CLI for AIBotManh development. Run with the reviewed virtual environment."""

import argparse
import getpass
import json
import os
from pathlib import Path
import plistlib
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aibotmanh.dev_control_state import ControlError, State, controller_lock
from aibotmanh import dev_reports
from aibotmanh.dev_controller import (
    APP_TOKEN_ENV, GITHUB_HEADERS, coding_scope, github_read, official_main, propose_campaign, qualified_issue,
    repository_sha, run, runner_availability,
)
from aibotmanh.dev_telegram import TOKEN_ENV, Telegram, paired_bot, token_from_environment, verify_connection

LABEL = 'com.aibotmanh.development-controller'


def default_directory():
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'AIBotManh' / 'DevelopmentController'
    return Path.home() / '.local' / 'state' / 'aibotmanh-development-controller'


def keychain_token(service):
    if sys.platform != 'darwin':
        raise ControlError('Keychain chỉ dùng trên macOS.')
    try:
        result = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', service,
                                 '-a', getpass.getuser(), '-w'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=12, check=False)
        if not result.returncode and 0 < len(result.stdout) <= 1024:
            if token := result.stdout.decode('utf-8').strip():
                return token
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pass
    raise ControlError('Không đọc được mục Keychain đúng tên cho controller.') from None


def api_owner_service(port):
    return f'{LABEL}.runtime-app.{port}'


def api_owner_token(port):
    try:
        return keychain_token(api_owner_service(port))
    except ControlError:
        return keychain_token(LABEL + '.app')


def telegram_token(*, keychain=False):
    if keychain:
        return keychain_token(LABEL + '.telegram'), 'keychain'
    if os.getenv(TOKEN_ENV):
        return token_from_environment(), 'env'
    if sys.platform == 'darwin':
        try:
            return keychain_token(LABEL + '.telegram'), 'keychain'
        except ControlError:
            if not sys.stdin.isatty():
                raise ControlError('Chưa có Bot Token trong Keychain hoặc môi trường. Chạy run trong Terminal để nhập ẩn.') from None
    return token_from_environment(prompt=True), 'prompt'


def use_telegram(args, state):
    return not args.once and not args.local_only and (
        args.telegram or args.keychain or bool(state.control()['bot_id']))


def launch_config(state, port, coding_keychain, audit_project, github_project):
    config = {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(Path(__file__).resolve()), '--state-dir', str(state.directory),
                             'run', '--telegram', '--keychain', '--api-port', str(port)],
        'WorkingDirectory': str(ROOT), 'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False},
        'ThrottleInterval': 10,
    }
    if coding_keychain:
        config['ProgramArguments'].append('--coding-keychain')
    if audit_project:
        config['ProgramArguments'].extend(['--audit-project', str(audit_project)])
    if github_project:
        config['ProgramArguments'].extend(['--github-project', str(github_project)])
    return config


def launch_agent(state, port, confirmed, coding_keychain, audit_project, github_project):
    if sys.platform != 'darwin' or not confirmed:
        raise ControlError('Cần macOS và xác nhận rõ bằng --confirm để cài LaunchAgent.')
    bot_id = state.control()['bot_id']
    if not bot_id:
        raise ControlError('Không tìm thấy liên kết Telegram trong thư mục trạng thái đã chọn.')
    if github_project and not coding_keychain:
        raise ControlError('Nhận Issue chạy nền cần --coding-keychain để gọi API local.')
    verify_connection(Telegram(keychain_token(LABEL + '.telegram')), bot_id)
    if coding_keychain and len(api_owner_token(port)) < 32:
        raise ControlError('Token owner AIBotManh trong Keychain chưa hợp lệ.')
    path = Path.home() / 'Library' / 'LaunchAgents' / (LABEL + '.plist')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = launch_config(state, port, coding_keychain, audit_project, github_project)
    if path.is_symlink():
        raise ControlError('LaunchAgent hiện có là symlink.')
    if path.exists():
        with path.open('rb') as stream:
            existing = stream.read(16385)
        if len(existing) > 16384 or plistlib.loads(existing) != config:
            raise ControlError('LaunchAgent hiện có dùng cấu hình khác. Cần xem lại plist trước khi thay đổi.')
    else:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            plistlib.dump(config, stream)
    domain = f'gui/{os.getuid()}'
    if launchctl_loaded(domain):
        print('LaunchAgent của controller đã được nạp.')
        return
    with controller_lock(state):
        pass
    result = subprocess.run(['/bin/launchctl', 'bootstrap', domain, str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
    if result.returncode or not launchctl_loaded(domain):
        raise ControlError('Chưa xác minh được bootstrap. Kiểm tra launchctl và chạy lại cùng lệnh khi sẵn sàng.')
    print('Đã nạp LaunchAgent của controller.')


def launchctl_loaded(domain):
    return subprocess.run(['/bin/launchctl', 'print', f'{domain}/{LABEL}'], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                          check=False).returncode == 0


def show_job(job):
    print(json.dumps({key: job[key] for key in ('id', 'action', 'base_sha', 'fingerprint', 'state', 'expires_at')},
                     ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state-dir', type=Path, default=default_directory())
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('status', 'pause', 'resume', 'stop', 'queue-verify'):
        sub.add_parser(name)
    setup = sub.add_parser('setup-telegram')
    setup.add_argument('--keychain', action='store_true')
    doctor = sub.add_parser('telegram-doctor')
    doctor.add_argument('--keychain', action='store_true')
    start = sub.add_parser('run')
    start.add_argument('--once', action='store_true')
    start_mode = start.add_mutually_exclusive_group()
    start_mode.add_argument('--telegram', action='store_true')
    start_mode.add_argument('--local-only', action='store_true')
    start.add_argument('--keychain', action='store_true')
    start.add_argument('--coding-keychain', action='store_true')
    start.add_argument('--audit-project', type=int)
    start.add_argument('--github-project', type=int)
    start.add_argument('--api-port', type=int, default=8000)
    launch = sub.add_parser('install-launchd')
    launch.add_argument('--api-port', type=int, default=8000)
    launch.add_argument('--confirm', action='store_true')
    launch.add_argument('--coding-keychain', action='store_true')
    launch.add_argument('--audit-project', type=int)
    launch.add_argument('--github-project', type=int)
    coding = sub.add_parser('queue-coding')
    coding.add_argument('--project-id', required=True, type=int)
    coding.add_argument('--issue', required=True, type=int)
    coding.add_argument('--instruction-file', type=Path, required=True)
    coding.add_argument('--after', action='append', default=[], metavar='JOB_ID')
    coding.add_argument('paths', nargs='+')
    campaign = sub.add_parser('queue-campaign')
    campaign.add_argument('--project-id', type=int, required=True)
    progress = sub.add_parser('queue-report')
    progress.add_argument('--task', required=True)
    progress.add_argument('--sha', required=True)
    progress.add_argument('--outcome', required=True, choices=dev_reports.OUTCOMES)
    progress.add_argument('--detail', required=True, choices=dev_reports.DETAILS)
    progress.add_argument('--ci-run', type=int)
    sub.add_parser('report-status').add_argument('receipt')
    local = sub.add_parser('enable-local-codex')
    local.add_argument('--retry-issue', type=int)
    for command in ('approve', 'reject'):
        decision = sub.add_parser(command)
        decision.add_argument('job')
        decision.add_argument('fingerprint')
    args = parser.parse_args()
    try:
        for project in (getattr(args, 'audit_project', None), getattr(args, 'github_project', None)):
            if project is not None and not 1 <= project <= 2**63 - 1:
                raise ControlError('Project ID không hợp lệ.')
        if not 1 <= getattr(args, 'api_port', 8000) <= 65535:
            raise ControlError('Cổng API local không hợp lệ.')
        state = State(args.state_dir, ROOT)
        if args.command == 'status':
            print(json.dumps({**state.status(), 'executables_on_path': runner_availability()}, ensure_ascii=False, indent=2))
        elif args.command in {'pause', 'resume', 'stop'}:
            state.mode({'pause': 'paused', 'resume': 'running', 'stop': 'stopped'}[args.command])
            print('Đã lưu chế độ controller.')
        elif args.command == 'queue-verify':
            show_job(state.queue('verify', repository_sha(ROOT), {}))
        elif args.command == 'queue-campaign':
            if not 1 <= args.project_id <= 2**63 - 1:
                raise ControlError('Project ID không hợp lệ.')
            show_job(propose_campaign(state, args.project_id))
        elif args.command == 'queue-report':
            dev_reports.validate(args.task, args.sha, args.outcome, args.detail, args.ci_run)
            matched = subprocess.run(['git', 'merge-base', '--is-ancestor', args.sha, 'refs/heads/main'],
                                     cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            if matched.returncode:
                raise ControlError('SHA báo cáo cần thuộc lịch sử main local.')
            if args.ci_run is not None:
                try:
                    GITHUB_HEADERS['Authorization'] = 'Bearer ' + keychain_token(LABEL + '.github')
                except ControlError:
                    pass  # Public repositories may verify CI without credentials.
                dev_reports.verify_ci(github_read, args.sha, args.ci_run)
            print(json.dumps(dev_reports.enqueue(state, args.task, args.sha, args.outcome, args.detail, args.ci_run),
                             ensure_ascii=False))
        elif args.command == 'report-status':
            print(json.dumps(dev_reports.receipt(state, args.receipt), ensure_ascii=False))
        elif args.command == 'enable-local-codex':
            if args.retry_issue is not None:
                GITHUB_HEADERS['Authorization'] = 'Bearer ' + keychain_token(LABEL + '.github')
                state.enable_local_coding(args.retry_issue, official_main(), qualified_issue(args.retry_issue))
            else:
                state.enable_local_coding()
            print('Đã chọn Local Codex Runtime qua ChatGPT cho controller.')
        elif args.command == 'queue-coding':
            path = args.instruction_file.resolve()
            if not path.is_relative_to(ROOT) and not path.is_relative_to(state.directory):
                raise ControlError('File yêu cầu phải nằm trong workspace hoặc thư mục controller.')
            with path.open('rb') as stream:
                body = stream.read(21000)
            if len(body) >= 21000:
                raise ControlError('File yêu cầu quá dài.')
            sha, scope = coding_scope(ROOT, args.project_id, args.issue, body.decode('utf-8').strip(), args.paths)
            if args.after:
                scope['after'] = sorted(set(args.after))
            show_job(state.queue('coding', sha, scope, issue=args.issue))
        elif args.command in {'approve', 'reject'}:
            if not state.decide_local(args.job, args.fingerprint, 'approved' if args.command == 'approve' else 'rejected'):
                raise ControlError('Fingerprint không khớp hoặc yêu cầu đã hết hạn/đã xử lý.')
            print('Đã lưu quyết định.')
        elif args.command == 'setup-telegram':
            with controller_lock(state):
                token, _ = telegram_token(keychain=args.keychain)
                state.pair(*paired_bot(Telegram(token)))
            print('Đã lưu liên kết owner. Controller đang tạm dừng.')
        elif args.command == 'telegram-doctor':
            owner = state.control()
            if not owner['bot_id']:
                raise ControlError('Controller chưa có liên kết Telegram.')
            token, source = telegram_token(keychain=args.keychain)
            verify_connection(Telegram(token), owner['bot_id'])
            print(json.dumps({'token_source': source, 'paired_bot_verified': True, 'webhook_active': False,
                              'runtime': state.status()['telegram']}, ensure_ascii=False, indent=2))
        elif args.command == 'install-launchd':
            launch_agent(state, args.api_port, args.confirm, args.coding_keychain, args.audit_project, args.github_project)
        else:
            bot = None
            source = None
            if args.local_only and args.keychain:
                raise ControlError('--local-only không dùng cùng --keychain.')
            if use_telegram(args, state):
                token, source = telegram_token(keychain=args.keychain)
                bot = Telegram(token)
            if args.coding_keychain:
                os.environ[APP_TOKEN_ENV] = api_owner_token(args.api_port)
            if state.coding_runtime() == 'chatgpt':
                try:
                    GITHUB_HEADERS['Authorization'] = 'Bearer ' + keychain_token(LABEL + '.github')
                except ControlError:
                    pass
            if args.github_project and (args.once or len(os.getenv(APP_TOKEN_ENV, '')) < 32):
                raise ControlError('Nhận Issue GitHub cần tiến trình liên tục và token owner API local.')

            def terminate(_signum, _frame):
                raise SystemExit(0)

            signal.signal(signal.SIGTERM, terminate)
            run(ROOT, state, bot, port=args.api_port, once=args.once, audit_project=args.audit_project,
                token_source=source, github_project=args.github_project)
        return 0
    except (KeyboardInterrupt, EOFError):
        return 130
    except ControlError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, subprocess.SubprocessError):
        print('Controller gặp lỗi truy cập hoặc tiến trình. Kiểm tra trạng thái và cấu hình.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
