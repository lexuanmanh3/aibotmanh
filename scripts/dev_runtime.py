"""Run the development API on macOS against an explicitly selected SQLite workspace."""

import argparse
from contextlib import suppress
import getpass
import hmac
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import socket
import sqlite3
import subprocess
import sys

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aibotmanh.dev_control_state import ControlError
from aibotmanh.dev_controller import APP_TOKEN_ENV, _local_api
from aibotmanh.google_sheets import CREDENTIAL_FILE, open_credential_file
from aibotmanh.local_test import LaunchError, LaunchOptions, local_provider_vault_key, prepare_environment
from aibotmanh.mcp_local import SOURCE_ENV, source_profile
from aibotmanh.oauth_vault import PROVIDER_VAULT_KEY
from aibotmanh.openclaw import DEFAULT_URL as OPENCLAW_DEFAULT_URL, credential as gateway_credential
from aibotmanh.providers import ConfigurationError
from aibotmanh.sensitive import SECRET_NAMES, reject_secrets
from aibotmanh.storage import SCHEMA_VERSION, connect
from scripts.dev_controller import LABEL as CONTROLLER_LABEL, api_owner_service, api_owner_token, keychain_token

LABEL = 'com.aibotmanh.local-api'


class RuntimeOwnerKeyError(ControlError):
    pass


def existing_database(path, *, allow_v15_upgrade=False):
    if path.is_symlink() or not path.is_file():
        raise ControlError('Chọn một database SQLite hiện có để chạy API.')
    path = path.resolve()
    try:
        with connect(path, read_only=True) as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        raise ControlError('Không đọc được database SQLite đã chọn.') from None
    core = {'projects', 'coding_settings', 'system_check_reports'}
    current = version == SCHEMA_VERSION and 'tool_checks' in tables
    upgradeable = allow_v15_upgrade and version == 15 and {'google_sheet_sources', 'chat_sheet_evidence'} <= tables
    if not (current or upgradeable) or not core <= tables:
        raise ControlError('Cần database AIBotManh ở schema hiện tại. Kiểm tra workspace, bản sao lưu và migration.')
    return path


def runtime_environment(database, port):
    try:
        owner = api_owner_token(port)
        environment = prepare_environment(LaunchOptions(port=port, db_path=database), base={'APP_TOKEN': owner})
    except (ControlError, LaunchError):
        raise RuntimeOwnerKeyError('Token owner API trong Keychain còn thiếu hoặc sai định dạng.') from None
    if os.name == 'posix' and not os.getenv(PROVIDER_VAULT_KEY):
        with suppress(OSError, ValueError):
            environment[PROVIDER_VAULT_KEY] = local_provider_vault_key(database, create=False)
    try:
        github = keychain_token(CONTROLLER_LABEL + '.github')
    except ControlError:
        github = ''
    if github != owner and re.fullmatch(r'(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{25,}', github):
        environment['CODING_GITHUB_TOKEN'] = github
    if not os.getenv(CREDENTIAL_FILE):
        with suppress(ControlError, OSError, ValueError):
            path = Path(keychain_token(f'{LABEL}.sheets-file.{port}'))
            if path.is_absolute():
                resolved = path.resolve(strict=True)
                if not resolved.is_relative_to(ROOT):
                    with open_credential_file(path):
                        environment[CREDENTIAL_FILE] = str(resolved)
    if (CREDENTIAL_FILE in environment or os.getenv(CREDENTIAL_FILE)) and not os.getenv(SOURCE_ENV):
        with suppress(ControlError):
            source = keychain_token(f'{LABEL}.sheets-mcp.{port}')
            if source_profile(source):
                environment[SOURCE_ENV] = source
    if not os.getenv('OPENCLAW_GATEWAY_TOKEN') and os.getenv('OPENCLAW_GATEWAY_URL', OPENCLAW_DEFAULT_URL) == OPENCLAW_DEFAULT_URL:
        with suppress(ControlError, ConfigurationError, HTTPException):
            token = keychain_token(f'{LABEL}.openclaw.{port}')
            gateway_credential(OPENCLAW_DEFAULT_URL, override=token)
            reject_secrets(token, configured=[environment.get(name, '') for name in SECRET_NAMES])
            environment['OPENCLAW_GATEWAY_TOKEN'] = token
    return environment


def provision_owner_key(port):
    account = getpass.getuser()
    if not re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.-]*', account):
        raise ControlError('Không xác minh được tên tài khoản Keychain.')
    service = api_owner_service(port)
    token = secrets.token_urlsafe(32)
    # The system tool reads one command from stdin. The generated value stays out of argv and output.
    subprocess.run(['/usr/bin/security', '-i'],
                   input=f'add-generic-password -a {account} -s {service} -w {token}\n', text=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=12, check=False)
    if not hmac.compare_digest(keychain_token(service), token):
        raise ControlError('Không xác minh được khóa owner mới. Mục Keychain cũ vẫn cần được kiểm tra.')


def launch_config(database, port):
    return {
        'Label': LABEL,
        'ProgramArguments': [sys.executable, str(Path(__file__).resolve()), '--port', str(port), 'serve',
                             '--database', str(database)],
        'WorkingDirectory': str(ROOT),
        'RunAtLoad': True,
        'KeepAlive': {'SuccessfulExit': False},
        'ThrottleInterval': 10,
    }


def launchctl(*args):
    return subprocess.run(['/bin/launchctl', *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=15, check=False).returncode


def install(database, port, confirm, provision=False):
    if sys.platform != 'darwin' or not confirm:
        raise ControlError('Cần macOS và --confirm để nạp LaunchAgent API.')
    config = launch_config(database, port)
    path = Path.home() / 'Library' / 'LaunchAgents' / (LABEL + '.plist')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    domain = f'gui/{os.getuid()}'
    loaded = launchctl('print', f'{domain}/{LABEL}') == 0
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ControlError('Plist API phải là file thường.')
    if path.exists():
        with path.open('rb') as stream:
            data = stream.read(16385)
        if len(data) > 16384 or plistlib.loads(data) != config:
            raise ControlError('LaunchAgent API hiện có dùng cấu hình khác.')
        if loaded:
            print('LaunchAgent API đã được nạp.')
            return
    elif loaded:
        raise ControlError('Đã có tiến trình cùng tên đang được launchd quản lý.')
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(('127.0.0.1', port))
        except OSError:
            raise ControlError('Cổng loopback API đang được dùng hoặc chưa bind được.') from None
    try:
        runtime_environment(database, port)
    except RuntimeOwnerKeyError:
        if not provision:
            raise
        provision_owner_key(port)
        runtime_environment(database, port)
    if not path.exists():
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, 'wb') as stream:
            plistlib.dump(config, stream)
    if launchctl('bootstrap', domain, str(path)) or launchctl('print', f'{domain}/{LABEL}'):
        raise ControlError('Chưa xác minh được LaunchAgent API sau bootstrap.')
    print('Đã nạp LaunchAgent API.')


def serve(database, port):
    import uvicorn

    from aibotmanh.api import create_app

    environment = runtime_environment(database, port)
    # This service reads its owner and coding credentials from Keychain.
    os.environ.pop('CODING_GITHUB_TOKEN', None)
    os.environ.update(environment)
    uvicorn.run(create_app(database, local_mcp_port=port), host='127.0.0.1', port=port, proxy_headers=False,
                access_log=False, log_level='error', timeout_graceful_shutdown=3)


def doctor(port, project, audit):
    os.environ[APP_TOKEN_ENV] = api_owner_token(port)
    user = _local_api(port, 'me', timeout=3)
    if not isinstance(user, dict) or user.get('owner') is not True:
        raise ControlError('Chưa xác minh được quyền owner tại API loopback.')
    settings = _local_api(port, f'coding/settings?project_id={project}', timeout=3)
    if audit:
        report = _local_api(port, f'system-checks?project_id={project}', payload={}, timeout=10)
    else:
        reports = _local_api(port, f'system-checks?project_id={project}&limit=1&current_runtime=true', timeout=3)
        report = reports[0] if isinstance(reports, list) and reports else {}
    print(json.dumps({'owner_verified': True, 'project_id': project,
                      'coding_enabled': settings.get('enabled') is True,
                      'coding_credential_configured': settings.get('credential_configured') is True,
                      'auditor_status': report.get('status'), 'auditor_created_at': report.get('created_at')},
                     ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    sub = parser.add_subparsers(dest='command', required=True)
    setup = sub.add_parser('install')
    setup.add_argument('--database', required=True, type=Path)
    setup.add_argument('--confirm', action='store_true')
    setup.add_argument('--provision-owner-key', action='store_true')
    start = sub.add_parser('serve')
    start.add_argument('--database', required=True, type=Path)
    check = sub.add_parser('doctor')
    check.add_argument('--project-id', type=int, required=True)
    check.add_argument('--run-audit', action='store_true')
    args = parser.parse_args()
    try:
        if not 1024 <= args.port <= 65535:
            raise ControlError('Cổng API phải nằm trong khoảng 1024–65535.')
        if args.command == 'doctor':
            if not 1 <= args.project_id <= 2**63-1:
                raise ControlError('Project ID không hợp lệ.')
            doctor(args.port, args.project_id, args.run_audit)
        else:
            database = existing_database(args.database, allow_v15_upgrade=args.command == 'serve')
            if args.command == 'install':
                install(database, args.port, args.confirm, args.provision_owner_key)
            else:
                serve(database, args.port)
        return 0
    except (ControlError, LaunchError) as error:
        print(str(error), file=sys.stderr)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        print('Chưa xác minh được cấu hình hoặc tiến trình API local.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
