"""Durable owner-only Telegram receipts for supervised development checkpoints."""

import re
import time

from aibotmanh.dev_campaign import TASK_ID
from aibotmanh.dev_control_state import ControlError, REPOSITORY, digest
from aibotmanh.dev_telegram import TelegramError


SHA = r'[a-f0-9]{40}'
REPORT_ID = r'[a-f0-9]{64}'
MAX_ATTEMPTS = 3
OUTCOMES = {'completed': 'đã kiểm thử và CI đạt', 'blocked': 'đang vướng',
            'failed': 'kiểm tra thất bại', 'needs_approval': 'cần owner xem xét'}
DETAILS = {
    'verified': 'Đã đối chiếu kết quả với CI của đúng commit.',
    'fixture_only': 'Đã qua kiểm thử fixture. Kiểm thử kết nối thật còn chờ.',
    'credential_missing': 'Thiếu credential có quyền theo phạm vi.',
    'runtime_unavailable': 'Runtime yêu cầu chưa sẵn sàng.',
    'checks_failed': 'Có kiểm tra chưa đạt. Xem bằng chứng trên Issue.',
    'monitor_blocked': 'Giám sát theo giờ có mục đang vướng. Gửi /report để xem kết quả.',
    'monitor_failed': 'Giám sát theo giờ có mục thất bại. Gửi /report để xem kết quả.',
    'github_unavailable': 'Chưa đọc được GitHub. Commit bên dưới là mốc đã xác minh trước đó. Gửi /report để xem kết quả.',
    'owner_review': 'Xem quyết định đang chờ trên Issue. Báo cáo này không phải nút phê duyệt.',
}
ALLOWED_DETAILS = {
    'completed': {'verified', 'fixture_only'},
    'blocked': {'credential_missing', 'runtime_unavailable', 'monitor_blocked', 'github_unavailable'},
    'failed': {'checks_failed', 'monitor_failed'}, 'needs_approval': {'owner_review'},
}
PUBLIC_COLUMNS = 'id,task,sha,outcome,detail,ci_run,delivery,attempts,confirmed_at,error'
MAIN_WORKFLOW_PATHS = {'.github/workflows/ci.yml', '.github/workflows/ci.yml@main',
                       '.github/workflows/ci.yml@refs/heads/main'}


def validate(task, sha, outcome, detail, ci_run):
    ci_valid = type(ci_run) is int and 1 <= ci_run < 2**63 if outcome == 'completed' else ci_run is None
    if (not re.fullmatch(TASK_ID, task) or not re.fullmatch(SHA, sha)
            or detail not in ALLOWED_DETAILS.get(outcome, ()) or not ci_valid):
        raise ControlError('Mã nhiệm vụ, SHA, kết quả, lý do hoặc CI không hợp lệ.')


def verify_ci(github_read, sha, run_id):
    run = github_read(f'/actions/runs/{run_id}')
    if (not isinstance(run, dict) or not isinstance(run.get('path'), str)
            or run.get('id') != run_id or run.get('head_sha') != sha or run.get('head_branch') != 'main'
            or run.get('event') != 'push' or run.get('path') not in MAIN_WORKFLOW_PATHS
            or run.get('status') != 'completed' or run.get('conclusion') != 'success'):
        raise ControlError('Chưa xác minh được CI push main thành công cho đúng SHA báo cáo.')


def pairing(owner):
    chat, user, bot = owner['owner_chat'], owner['owner_user'], owner['bot_id']
    if type(chat) is not int or type(user) is not int or chat != user or chat <= 0 or type(bot) is not int or bot <= 0:
        raise ControlError('Chưa có chat riêng của owner đã ghép.')
    return digest([bot, user, chat])


def enqueue(state, task, sha, outcome, detail, ci_run):
    validate(task, sha, outcome, detail, ci_run)
    report_id = digest([task, sha, outcome])
    now = time.time()
    with state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        owner = db.execute('SELECT owner_chat,owner_user,bot_id FROM control WHERE id=1').fetchone()
        db.execute('''INSERT INTO progress_reports(id,task,sha,outcome,detail,ci_run,pairing,created_at,available_at)
                      VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING''',
                   (report_id, task, sha, outcome, detail, ci_run, pairing(owner), now, now))
    return receipt(state, report_id)


def receipt(state, report_id):
    if not re.fullmatch(REPORT_ID, report_id):
        raise ControlError('Mã biên nhận không hợp lệ.')
    with state.db() as db:
        row = db.execute(f'SELECT {PUBLIC_COLUMNS} FROM progress_reports WHERE id=?', (report_id,)).fetchone()
    if not row:
        raise ControlError('Không tìm thấy biên nhận báo cáo.')
    return dict(row)


def claim(state, owner):
    with state.db() as db:
        db.execute('BEGIN IMMEDIATE')
        bound = pairing(owner)
        current = db.execute('SELECT owner_chat,owner_user,bot_id FROM control WHERE id=1').fetchone()
        if pairing(current) != bound:
            return None
        db.execute("""UPDATE progress_reports SET delivery='failed',error='pairing_changed'
                      WHERE delivery='queued' AND pairing<>?""", (bound,))
        row = db.execute('''UPDATE progress_reports SET delivery='sending',attempts=attempts+1
            WHERE id=(SELECT id FROM progress_reports WHERE delivery='queued' AND available_at<=? AND pairing=?
            ORDER BY created_at,id LIMIT 1) RETURNING *''', (time.time(), bound)).fetchone()
        return dict(row) if row else None


def text(report):
    repo = 'https://github.com/' + REPOSITORY
    lines = [f"AIBotManh · {report['task']} · {OUTCOMES[report['outcome']]}", DETAILS[report['detail']],
             f"Commit {repo}/commit/{report['sha']}"]
    if report['ci_run'] is not None:
        lines.append(f"CI {repo}/actions/runs/{report['ci_run']}")
    lines.append(f'Điều phối và bằng chứng {repo}/issues/7')
    return '\n'.join(lines)


def finish(state, report, delivery, *, error=None, delay=0):
    now = time.time()
    with state.db() as db:
        db.execute('''UPDATE progress_reports SET delivery=?,error=?,available_at=?,confirmed_at=?
            WHERE id=? AND delivery='sending' AND attempts=?''',
            (delivery, error, now + delay, now if delivery == 'confirmed' else None,
             report['id'], report['attempts']))


def deliver(bot, state, owner):
    if not (report := claim(state, owner)):
        return
    try:
        bot.send(owner['owner_chat'], text(report), link_preview_options={'is_disabled': True})
    except ControlError as error:
        code = error.code if isinstance(error, TelegramError) else 'telegram_transport'
        rejected = isinstance(error, TelegramError) and error.rejected
        if rejected and error.retry_after is not None and report['attempts'] < MAX_ATTEMPTS:
            finish(state, report, 'queued', error=code, delay=error.retry_after)
        else:
            finish(state, report, 'failed' if rejected else 'unknown', error=code)
        raise
    finish(state, report, 'confirmed')
