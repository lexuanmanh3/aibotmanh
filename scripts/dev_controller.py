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
from aibotmanh.dev_controller import APP_TOKEN_ENV, coding_scope, repository_sha, run, runner_availability
from aibotmanh.dev_telegram import Telegram, paired_bot, token_from_environment

LABEL = 'com.aibotmanh.development-controller'


def default_directory():
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'AIBotManh' / 'DevelopmentController'
    return Path.home() / '.local' / 'state' / 'aibotmanh-development-controller'


def keychain_token(service):
    if sys.platform != 'darwin':
        raise ControlError('Keychain chỉ dùng trên macOS.')
    result = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', service,
                             '-a', getpass.getuser(), '-w'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=12, check=False)
    if result.returncode or len(result.stdout) > 1024:
        raise ControlError('Chưa tìm được mục Keychain đúng tên cho controller.')
    return result.stdout.decode('utf-8').strip()


def launch_agent(state, port, confirmed, coding_keychain, audit_project):
    if sys.platform != 'darwin' or not confirmed:
        raise ControlError('Cần macOS và xác nhận rõ bằng --confirm để cài LaunchAgent.')
    if not state.control()['bot_id']:
        raise ControlError('Liên kết bot bằng setup-telegram trước khi cài LaunchAgent.')
    Telegram(keychain_token(LABEL + '.telegram'))
    path = Path.home() / 'Library' / 'LaunchAgents' / (LABEL + '.plist')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise ControlError('LaunchAgent đã tồn tại. Giữ nguyên cấu hình hiện có.')
    config = {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(Path(__file__).resolve()), '--state-dir', str(state.directory),
                             'run', '--telegram', '--keychain', '--api-port', str(port)],
        'WorkingDirectory': str(ROOT), 'RunAtLoad': True, 'KeepAlive': {'SuccessfulExit': False},
        'ThrottleInterval': 10,
    }
    if coding_keychain:
        if len(keychain_token(LABEL + '.app')) < 32:
            raise ControlError('Token owner AIBotManh trong Keychain chưa hợp lệ.')
        config['ProgramArguments'].append('--coding-keychain')
    if audit_project:
        config['ProgramArguments'].extend(['--audit-project', str(audit_project)])
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'wb') as stream:
        plistlib.dump(config, stream)
    result = subprocess.run(['/bin/launchctl', 'bootstrap', f'gui/{os.getuid()}', str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
    if result.returncode:
        raise ControlError('launchctl từ chối bootstrap. Kiểm tra LaunchAgent đã ghi trước khi thử lại.')
    print('Đã nạp LaunchAgent của controller.')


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
    start = sub.add_parser('run')
    start.add_argument('--once', action='store_true')
    start.add_argument('--telegram', action='store_true')
    start.add_argument('--keychain', action='store_true')
    start.add_argument('--coding-keychain', action='store_true')
    start.add_argument('--audit-project', type=int)
    start.add_argument('--api-port', type=int, default=8000)
    launch = sub.add_parser('install-launchd')
    launch.add_argument('--api-port', type=int, default=8000)
    launch.add_argument('--confirm', action='store_true')
    launch.add_argument('--coding-keychain', action='store_true')
    launch.add_argument('--audit-project', type=int)
    coding = sub.add_parser('queue-coding')
    coding.add_argument('--project-id', required=True, type=int)
    coding.add_argument('--issue', required=True, type=int)
    coding.add_argument('--instruction-file', type=Path, required=True)
    coding.add_argument('--after', action='append', default=[], metavar='JOB_ID')
    coding.add_argument('paths', nargs='+')
    for command in ('approve', 'reject'):
        decision = sub.add_parser(command)
        decision.add_argument('job')
        decision.add_argument('fingerprint')
    args = parser.parse_args()
    try:
        if getattr(args, 'audit_project', None) is not None and not 1 <= args.audit_project <= 2**63 - 1:
            raise ControlError('Project ID của System Auditor không hợp lệ.')
        state = State(args.state_dir, ROOT)
        if args.command == 'status':
            print(json.dumps({**state.status(), 'executables_on_path': runner_availability()}, ensure_ascii=False, indent=2))
        elif args.command in {'pause', 'resume', 'stop'}:
            state.mode({'pause': 'paused', 'resume': 'running', 'stop': 'stopped'}[args.command])
            print('Đã lưu chế độ controller.')
        elif args.command == 'queue-verify':
            show_job(state.queue('verify', repository_sha(ROOT), {}))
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
                token = keychain_token(LABEL + '.telegram') if args.keychain else token_from_environment(prompt=True)
                state.pair(*paired_bot(Telegram(token)))
            print('Đã lưu liên kết owner. Controller đang tạm dừng.')
        elif args.command == 'install-launchd':
            launch_agent(state, args.api_port, args.confirm, args.coding_keychain, args.audit_project)
        else:
            bot = None
            if args.telegram and not args.once:
                token = keychain_token(LABEL + '.telegram') if args.keychain else token_from_environment(prompt=True)
                bot = Telegram(token)
            if args.coding_keychain:
                os.environ[APP_TOKEN_ENV] = keychain_token(LABEL + '.app')

            def terminate(_signum, _frame):
                raise KeyboardInterrupt()

            signal.signal(signal.SIGTERM, terminate)
            run(ROOT, state, bot, port=args.api_port, once=args.once, audit_project=args.audit_project)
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
