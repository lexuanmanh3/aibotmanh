"""Telegram transport and operator commands for the development controller."""

from datetime import datetime, timedelta, timezone
from getpass import getpass
import json
import os
import re
import secrets
import sys
import time
import unicodedata

from aibotmanh.dev_control_state import CAMPAIGN_SECONDS, ControlError
from aibotmanh.oauth_http import json_response
from aibotmanh.providers import ProviderError

TOKEN_ENV = 'AIBOTMANH_DEV_TELEGRAM_TOKEN'
TOKEN_PATTERN = r'[0-9]{6,16}:[A-Za-z0-9_-]{30,100}'
API_METHODS = {'getMe', 'getWebhookInfo', 'getUpdates', 'sendMessage', 'answerCallbackQuery'}
SAFE_CODES = {'http_400', 'http_401', 'http_403', 'http_404', 'http_409', 'http_429', 'http_5xx',
              'timeout', 'network_error', 'invalid_response', 'response_too_large', 'redirect_rejected',
              'webhook_enabled', 'bot_mismatch', 'telegram_transport', 'rejected'}
COMMANDS = {
    '/help': 'Xem lệnh và ví dụ tiếng Việt',
    '/status': 'Xem chế độ và tình trạng controller',
    '/progress': 'Xem tiến độ đã ghi nhận',
    '/tasks': 'Đếm việc còn lại và liệt kê việc chưa xong',
    '/pause': 'Tạm dừng nhận và gửi việc mới',
    '/resume': 'Tiếp tục xử lý hàng đợi',
    '/stop': 'Dừng hàng đợi và hủy duyệt chưa sử dụng',
    '/security': 'Xem kết quả kiểm tra và vấn đề an toàn',
    '/report': 'Xem báo cáo tiến độ và lỗi gần đây',
}
MODE_COMMANDS = {'/pause': 'paused', '/resume': 'running', '/stop': 'stopped'}
PHRASES = {
    'huong dan': '/help', 'tro giup': '/help', 'trang thai he thong': '/status',
    'he thong lam den dau roi': '/progress', 'tien do the nao roi': '/progress',
    'con bao nhieu nhiem vu': '/tasks', 'con bao nhieu viec': '/tasks',
    'dang gap loi gi': '/report', 'gui bao cao': '/report',
    'tiep tuc hoan thien he thong': '/resume', 'tiep tuc': '/resume',
    'tam dung': '/pause', 'tam dung he thong': '/pause',
    'dung he thong': '/stop', 'dung han': '/stop',
    'gui bao cao bao mat': '/security', 'bao cao bao mat': '/security',
}
JOB_LABELS = {
    'awaiting_approval': 'chờ duyệt', 'approved': 'đã duyệt', 'running': 'đang chạy',
    'remote_pending': 'đang chờ GitHub', 'waiting_ci': 'chờ CI',
    'review_required': 'chờ owner review', 'dispatch_unknown': 'đang đối soát lượt gửi',
    'verified': 'đã kiểm thử', 'reviewed': 'đã review', 'blocked': 'bị chặn',
    'stale': 'SHA hoặc Issue đã đổi', 'failed': 'thất bại', 'interrupted': 'bị ngắt',
    'rejected': 'đã hủy hoặc từ chối', 'expired': 'hết hạn duyệt',
    'campaign_active': 'đợt đã duyệt', 'campaign_exhausted': 'đã xét hết Issue trong đợt',
    'quota_paused': 'tạm dừng do giới hạn sử dụng ChatGPT',
    'system_accepted': 'checklist và CI main đã đạt',
}
COMPLETE_STATES = {'verified', 'reviewed', 'rejected', 'expired', 'campaign_exhausted', 'system_accepted'}
WATCH_LABELS = {'api_db_readiness': 'API/DB', 'security_auditor': 'Auditor', 'worker_leases': 'Lease worker',
                'queue': 'Hàng đợi', 'mcp_configuration': 'Cấu hình MCP', 'openclaw_configuration': 'Cấu hình OpenClaw',
                'telegram': 'Telegram', 'main_ci': 'CI main'}


class TelegramError(ControlError):
    def __init__(self, operation, code, *, rejected=False, retry_after=None):
        self.operation = operation if operation in API_METHODS else 'telegram'
        self.code = code if code in SAFE_CODES else 'telegram_transport'
        self.rejected = rejected
        self.retry_after = retry_after
        super().__init__(f'Telegram {self.operation}: {self.code}')


class Telegram:
    def __init__(self, token):
        if not re.fullmatch(TOKEN_PATTERN, token):
            raise ControlError('Telegram Bot Token chưa hợp lệ.')
        self._token = token

    def call(self, method, **payload):
        if method not in API_METHODS:
            raise ControlError('Telegram method nằm ngoài phạm vi.')
        try:
            data = json_response('https://api.telegram.org/bot' + self._token + '/' + method,
                                 {'Content-Type': 'application/json'}, data=json.dumps(payload).encode(),
                                 timeout=15, limit=300000, error_response_codes=(429,) if method == 'sendMessage' else ())
        except ProviderError as error:
            raise TelegramError(method, error.code) from None
        if data.get('ok') is False and type(data.get('error_code')) is int and 'result' not in data:
            code = f"http_{data['error_code']}"
            metadata = data.get('parameters')
            delay = metadata.get('retry_after') if isinstance(metadata, dict) and data['error_code'] == 429 else None
            retry_after = delay if type(delay) is int and 1 <= delay <= 3600 else None
            raise TelegramError(method, code, rejected=True, retry_after=retry_after) from None
        if data.get('ok') is not True or 'result' not in data:
            raise TelegramError(method, 'invalid_response')
        return data['result']

    def updates(self, offset):
        updates = self.call('getUpdates', offset=offset, limit=20, timeout=8,
                            allowed_updates=['message', 'callback_query'])
        if not isinstance(updates, list) or any(not isinstance(row, dict) for row in updates):
            raise TelegramError('getUpdates', 'invalid_response')
        return sorted(updates, key=lambda row: row.get('update_id') if type(row.get('update_id')) is int else -1)

    def send(self, chat, text, **extra):
        receipt = self.call('sendMessage', chat_id=chat, text=text[:3900], **extra)
        destination = receipt.get('chat') if isinstance(receipt, dict) else None
        if (not isinstance(destination, dict) or type(destination.get('id')) is not int
                or destination['id'] != chat or type(receipt.get('message_id')) is not int
                or receipt['message_id'] <= 0):
            raise TelegramError('sendMessage', 'invalid_response')
        return receipt


def identity(message, user):
    chat = message.get('chat', {})
    if not isinstance(chat, dict) or chat.get('type') != 'private' or not isinstance(user, dict):
        return None, None
    user_id, chat_id = user.get('id'), chat.get('id')
    if type(user_id) is int and type(chat_id) is int and 0 < user_id == chat_id < 2**63 - 1 and not user.get('is_bot'):
        return user_id, chat_id
    return None, None


def verify_connection(bot, expected_bot_id=None):
    account = bot.call('getMe')
    if (not isinstance(account, dict) or type(account.get('id')) is not int
            or not 0 < account['id'] < 2**63 - 1 or account.get('is_bot', True) is not True):
        raise TelegramError('getMe', 'invalid_response')
    if expected_bot_id is not None and account['id'] != expected_bot_id:
        raise TelegramError('getMe', 'bot_mismatch')
    webhook = bot.call('getWebhookInfo')
    if not isinstance(webhook, dict) or not isinstance(webhook.get('url'), str):
        raise TelegramError('getWebhookInfo', 'invalid_response')
    if webhook['url']:
        raise TelegramError('getWebhookInfo', 'webhook_enabled')
    username = account.get('username')
    return account['id'], username if isinstance(username, str) and re.fullmatch(r'[a-zA-Z0-9_]{3,64}', username) else None


def paired_bot(bot, *, input_line=input, emit=print):
    bot_id, _ = verify_connection(bot)
    challenge = '/pair ' + secrets.token_urlsafe(16)
    emit('Gửi trong chat riêng với bot: ' + challenge)
    offset = 0
    started = time.time()
    while time.time() - started < 120:
        batch = bot.updates(offset)
        for update in batch:
            update_id = update.get('update_id')
            if type(update_id) is not int or not 0 <= update_id < 2**63 - 1:
                continue
            offset = max(offset, update_id + 1)
            msg = update.get('message')
            if not isinstance(msg, dict) or msg.get('text') != challenge:
                continue
            user_id, chat_id = identity(msg, msg.get('from'))
            date = msg.get('date')
            if not user_id or type(date) is not int or not started - 2 <= date <= time.time() + 5:
                continue
            if input_line(f'User ID {user_id}, Chat ID {chat_id}. Nhập YES để liên kết và gửi tin thử: ') != 'YES':
                raise ControlError('Đã hủy liên kết Telegram.')
            bot.send(chat_id, 'AIBotManh Development Controller đã kết nối. Dùng /status để kiểm tra.')
            return bot_id, user_id, chat_id, offset
    raise ControlError('Hết thời gian xác minh Telegram. Chạy setup lại.')


def token_from_environment(*, prompt=False):
    token = os.getenv(TOKEN_ENV, '')
    if not token and prompt:
        if not sys.stdin.isatty():
            raise ControlError('Mở Terminal tương tác hoặc cấp token qua môi trường.')
        token = getpass('Telegram Bot Token: ').strip()
    if not token:
        raise ControlError('Chưa cấp Telegram Bot Token cho tiến trình controller.')
    return token


def report(state, command):
    if command == '/help':
        return ('AIBotManh Development Controller\n' + '\n'.join(f'{key} — {label}' for key, label in COMMANDS.items())
                + '\n\nCâu nhắn mẫu\nHệ thống làm đến đâu rồi?\nCòn bao nhiêu nhiệm vụ?\n'
                'Đang gặp lỗi gì?\nTiếp tục hoàn thiện hệ thống.\nGửi báo cáo bảo mật.')
    status = state.status()
    age = time.time() - status['heartbeat'] if status['heartbeat'] else None
    health = 'đang phản hồi' if age is not None and 0 <= age < 20 else 'chưa thấy heartbeat mới'
    mode = {'paused': 'tạm dừng', 'running': 'đang nhận việc', 'stopped': 'đã dừng'}[status['mode']]
    counts = status['counts']
    remaining = sum(count for key, count in counts.items() if key not in COMPLETE_STATES)
    completed = counts.get('verified', 0) + counts.get('reviewed', 0)
    lines = [f'Controller {mode} · {health}',
             f'Hàng đợi controller còn {remaining} việc · {completed} việc đã kiểm thử hoặc review']
    if status['coding_runtime'] == 'chatgpt':
        lines.append('Coding · Codex CLI local qua ChatGPT')
    if counts:
        lines.append(' · '.join(f'{value} {JOB_LABELS.get(key, key)}' for key, value in sorted(counts.items())))
    if command == '/pause':
        lines.append('Đã tạm dừng nhận và gửi việc mới. Lượt đã gửi vẫn được đối soát.')
    elif command == '/stop':
        lines.append('Đã dừng hàng đợi và hủy duyệt chưa dùng. Lượt đã gửi vẫn được đối soát. Dùng /resume để tiếp tục.')
    if command in {'/progress', '/tasks', '/report', '/security'}:
        jobs = status['active'] if command == '/tasks' else status['recent']
        lines.extend(job_line(job) for job in jobs)
    if command in {'/report', '/security'}:
        lines.append('Vấn đề gần đây')
        lines.extend([job_line(job) for job in status['problems']] or ['Chưa ghi nhận tác vụ lỗi hoặc bị chặn.'])
        if status['intake']['outcome']:
            lines.append('Nhận Issue GitHub · ' + status['intake']['outcome'])
        if status['reconciliation']['error']:
            lines.append(f"Issue #{status['reconciliation']['issue']} · {status['reconciliation']['error']}")
        if status['telegram']['error_code']:
            lines.append(f"Lỗi Telegram gần nhất · {status['telegram']['error_operation']} / {status['telegram']['error_code']}")
        monitor = status.get('ops_watch', {})
        if watch := monitor.get('checks'):
            checked_at = datetime.fromtimestamp(monitor['at'], timezone(timedelta(hours=7)))
            lines.append(f"Giám sát {checked_at:%d/%m %H:%M} (VN) · " + ' · '.join(
                f'{label} {watch[code]}' for code, label in WATCH_LABELS.items() if code in watch))
    if command == '/security':
        verified = status['last_verification']
        lines.append('Kiểm tra repository gần nhất · ' + (job_line(verified) if verified else 'chưa chạy'))
    return '\n'.join(lines)


def job_line(job):
    task = ('Đợt phát triển' if job['action'] == 'campaign' else
            f"Issue #{job['issue']}" if job['issue'] else 'Kiểm tra repository')
    evidence = job['evidence']
    if evidence.startswith('github_ci_requires_approval:'):
        evidence = 'GitHub yêu cầu cho phép chạy CI · ' + evidence.partition(':')[2]
    elif evidence.startswith('candidate_ci_dispatch_unconfirmed:'):
        evidence = 'Draft PR đã có, đang đối soát lượt CI · ' + evidence.partition(':')[2]
    elif evidence.startswith('candidate_ci_pass:'):
        evidence = 'CI đã qua · xem diff và review SHA ' + evidence.partition(':')[2]
    elif evidence == 'chatgpt_usage_limit':
        evidence = 'ChatGPT đã chạm hạn mức. Gửi /resume khi hạn mức được cấp lại.'
    suffix = f' · {evidence}' if evidence else ''
    return f"{task} · {job['base_sha'][:12]} · {JOB_LABELS.get(job['state'], job['state'])}{suffix}"


def deliver_notice(bot, state, chat):
    if not (job := state.pending_notice()):
        return
    scope = json.loads(job['scope'])
    if job['action'] == 'campaign':
        entries = []
        for entry in scope['issues']:
            paths = ', '.join(entry['scope']['paths'])
            entries.append(f"{entry['scope']['task_id']} · https://github.com/lexuanmanh3/aibotmanh/issues/{entry['number']}\n"
                           + (paths if len(paths) <= 750 else paths[:750] + '… xem đầy đủ trong Issue'))
        runtime = ('Codex CLI local dùng hạn mức ChatGPT.' if state.coding_runtime() == 'chatgpt'
                   else 'Workflow có thể tốn phí model.')
        detail = (f"Dự án {scope['project_id']} · tối đa {len(entries)} lượt workflow trong {CAMPAIGN_SECONDS // 3600} giờ.\n"
                  f"Đích {scope['destination']}. {runtime}\n"
                  "SHA bên dưới là bản checklist ban đầu. Mỗi lượt kiểm lại SHA main hiện hành.\n" + '\n'.join(entries))
    else:
        runtime = ('Codex CLI local dùng hạn mức ChatGPT. Có tối đa một lượt sửa theo review.'
                   if state.coding_runtime() == 'chatgpt' else
                   'Workflow có thể phát sinh phí model, gồm tối đa một bản sửa bổ sung nếu đã bật.')
        detail = ("Kiểm regression, HTTP, credential patterns trên bản Git đã duyệt."
              if job['action'] == 'verify' else
              f"https://github.com/lexuanmanh3/aibotmanh/issues/{job['issue']}\n"
              f"Project {scope['project_id']} · Phạm vi {', '.join(scope['paths'])}\n"
              f"Tóm tắt yêu cầu · {scope['instruction'][:600]}" + ('…' if len(scope['instruction']) > 600 else '')
              + '\n' + runtime)
    deadline = datetime.fromtimestamp(job['expires_at'], timezone(timedelta(hours=7)))
    text = (f"Yêu cầu duyệt {'đợt phát triển' if job['action'] == 'campaign' else job['action']}\n{detail}\nSHA {job['base_sha']}\n"
            f"Fingerprint {job['fingerprint']}\nHạn {deadline:%d/%m/%Y %H:%M} (giờ Việt Nam)")
    bot.send(chat, text, reply_markup={'inline_keyboard': [[
        {'text': 'Duyệt', 'callback_data': 'a:' + job['id']},
        {'text': 'Từ chối', 'callback_data': 'r:' + job['id']},
    ]]})
    state.mark_announced(job['id'])


def _command(message, username):
    text = message.get('text')
    date = message.get('date')
    if not isinstance(text, str) or type(date) is not int:
        return None
    text = text.strip()
    if text.startswith('/'):
        name = text.split(maxsplit=1)[0]
        command, separator, mention = name.casefold().partition('@')
        if separator and (not username or mention != username.casefold()):
            return None
        if name != text or command not in COMMANDS:
            command = '/help'
    else:
        text = unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
        text = ''.join(char for char in text if not unicodedata.combining(char))
        command = PHRASES.get(' '.join(text.rstrip(' .?!').split()))
    age = time.time() - date
    if not -5 <= age <= 86400:
        return None
    if not command and not text:
        return None
    if command in MODE_COMMANDS and (age > 300 or message.get('forward_origin') or message.get('via_bot')):
        return None
    return command or '/help'


def handle_update(bot, state, update, *, username=None, security_summary=None):
    callback = update.get('callback_query')
    message = update.get('message')
    decision = None
    command = None
    if isinstance(callback, dict) and isinstance(callback.get('message'), dict):
        user, chat = identity(callback['message'], callback.get('from'))
        data = callback.get('data')
        if isinstance(data, str) and re.fullmatch(r'[ar]:[a-f0-9]{32}', data):
            decision = (data[2:], 'approved' if data[0] == 'a' else 'rejected')
    elif isinstance(message, dict):
        user, chat = identity(message, message.get('from'))
        command = _command(message, username)
    else:
        user, chat = None, None
    result = state.telegram(update.get('update_id'), user, chat, mode=MODE_COMMANDS.get(command), decision=decision)
    if result == 'duplicate':
        return
    if result == 'denied':
        state.telegram_diagnostic(outcome='ignored_identity')
        return
    state.telegram_diagnostic(command=command or ('callback' if decision else None),
                              outcome=result if command or decision else 'ignored_command')
    if decision and isinstance(callback.get('id'), str):
        bot.call('answerCallbackQuery', callback_query_id=callback['id'],
                 text='Đã ghi nhận.' if result == 'accepted' else 'Yêu cầu hết hạn hoặc đã xử lý.')
    elif command:
        text = report(state, command)
        if command in {'/security', '/report'} and security_summary is not None:
            text += '\n' + security_summary()
        bot.send(chat, text)
        state.telegram_diagnostic(command=command, outcome='replied', replied=True)
