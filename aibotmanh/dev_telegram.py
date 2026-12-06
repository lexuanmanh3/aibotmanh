"""Telegram transport and operator commands for the development controller."""

from getpass import getpass
import json
import os
import re
import secrets
import sys
import time

from aibotmanh.dev_control_state import ControlError
from aibotmanh.oauth_http import json_response
from aibotmanh.providers import ProviderError

TOKEN_ENV = 'AIBOTMANH_DEV_TELEGRAM_TOKEN'
TOKEN_PATTERN = r'[0-9]{6,16}:[A-Za-z0-9_-]{30,100}'


class Telegram:
    def __init__(self, token):
        if not re.fullmatch(TOKEN_PATTERN, token):
            raise ControlError('Telegram Bot Token chưa hợp lệ.')
        self._token = token

    def call(self, method, **payload):
        if method not in {'getMe', 'getWebhookInfo', 'getUpdates', 'sendMessage', 'answerCallbackQuery'}:
            raise ControlError('Telegram method nằm ngoài phạm vi.')
        try:
            data = json_response('https://api.telegram.org/bot' + self._token + '/' + method,
                                 {'Content-Type': 'application/json'}, data=json.dumps(payload).encode(),
                                 timeout=15, limit=300000)
        except ProviderError as error:
            code = error.code if error.code in {'http_401', 'http_403', 'http_429', 'timeout'} else 'telegram_transport'
            raise ControlError('Telegram: ' + code) from None
        if data.get('ok') is not True or 'result' not in data:
            raise ControlError('Telegram chưa xác nhận request.')
        return data['result']

    def updates(self, offset):
        updates = self.call('getUpdates', offset=offset, limit=20, timeout=8,
                            allowed_updates=['message', 'callback_query'])
        if not isinstance(updates, list) or any(not isinstance(row, dict) for row in updates):
            raise ControlError('Telegram trả danh sách update không hợp lệ.')
        return sorted(updates, key=lambda row: row.get('update_id') if type(row.get('update_id')) is int else -1)

    def send(self, chat, text, **extra):
        return self.call('sendMessage', chat_id=chat, text=text[:3900], **extra)


def identity(message, user):
    chat = message.get('chat', {})
    if not isinstance(chat, dict) or chat.get('type') != 'private' or not isinstance(user, dict):
        return None, None
    user_id, chat_id = user.get('id'), chat.get('id')
    if type(user_id) is int and type(chat_id) is int and 0 < user_id == chat_id < 2**63 - 1 and not user.get('is_bot'):
        return user_id, chat_id
    return None, None


def paired_bot(bot, *, input_line=input, emit=print):
    account = bot.call('getMe')
    webhook = bot.call('getWebhookInfo')
    if not isinstance(webhook, dict) or webhook.get('url'):
        raise ControlError('Bot đang dùng webhook. Hãy dùng bot riêng chưa cài webhook.')
    if not isinstance(account, dict) or type(account.get('id')) is not int or not account.get('is_bot'):
        raise ControlError('Không xác định được Telegram Bot.')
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
            return account['id'], user_id, chat_id, offset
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
    status = state.status()
    age = time.time() - status['heartbeat'] if status['heartbeat'] else None
    health = 'đang phản hồi' if age is not None and 0 <= age < 20 else 'chưa thấy heartbeat mới'
    mode = {'paused': 'tạm dừng', 'running': 'đang nhận việc', 'stopped': 'đã dừng'}[status['mode']]
    counts = ', '.join(f'{key}: {value}' for key, value in sorted(status['counts'].items())) or 'chưa có tác vụ'
    lines = [f'Controller {mode} · {health}', counts]
    if command in {'/progress', '/report', '/security'}:
        for job in status['recent']:
            lines.append(f"{job['action']} · {job['base_sha'][:12]} · {job['state']} · {job['evidence'] or 'chưa có bằng chứng'}")
    if command == '/security':
        lines.append('Các lệnh Telegram được giới hạn. Quyền phát hành gắn với SHA và yêu cầu duyệt.')
    return '\n'.join(lines)


def deliver_notice(bot, state, chat):
    if not (job := state.pending_notice()):
        return
    scope = json.loads(job['scope'])
    detail = ("Kiểm regression, HTTP, credential patterns trên bản Git đã duyệt."
              if job['action'] == 'verify' else
              f"Issue #{job['issue']} · Project {scope['project_id']}\n"
              f"Phạm vi: {', '.join(scope['paths'])}")
    text = (f"Yêu cầu duyệt {job['action']}\n{detail}\nSHA {job['base_sha']}\n"
            f"Fingerprint {job['fingerprint']}\nHạn {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(job['expires_at']))}")
    bot.send(chat, text, reply_markup={'inline_keyboard': [[
        {'text': 'Duyệt', 'callback_data': 'a:' + job['id']},
        {'text': 'Từ chối', 'callback_data': 'r:' + job['id']},
    ]]})
    state.mark_announced(job['id'])


def handle_update(bot, state, update, *, security_summary=None):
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
        date = message.get('date')
        if type(date) is int and -5 <= time.time() - date <= 300:
            command = message.get('text')
            if not isinstance(command, str):
                command = None
    else:
        user, chat = None, None
    modes = {'/pause': 'paused', '/resume': 'running', '/stop': 'stopped'}
    result = state.telegram(update.get('update_id'), user, chat, mode=modes.get(command), decision=decision)
    if result in {'denied', 'duplicate'}:
        return
    if decision and isinstance(callback.get('id'), str):
        bot.call('answerCallbackQuery', callback_query_id=callback['id'],
                 text='Đã ghi nhận.' if result == 'accepted' else 'Yêu cầu hết hạn hoặc đã xử lý.')
    elif command in {'/status', '/progress', '/report', '/security', *modes}:
        text = report(state, command)
        if command == '/security' and security_summary is not None:
            text += '\n' + security_summary()
        bot.send(chat, text)
