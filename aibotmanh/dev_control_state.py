"""Durable operator state for the standalone development controller."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time


class ControlError(RuntimeError):
    pass


MODES = {'paused', 'running', 'stopped'}
PENDING = ('approved', 'awaiting_approval')
APPROVAL_SECONDS = 900
CAMPAIGN_SECONDS = 86400
TELEGRAM_OFFSET_IDLE = 7 * 86400
RUN_BUDGET = 8
REPOSITORY = 'lexuanmanh3/aibotmanh'
CHATGPT_RUNNERS = {'chatgpt', 'chatgpt-retry'}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


class State:
    def __init__(self, directory, repository_root):
        self.directory = Path(directory).expanduser().absolute()
        root = Path(repository_root).resolve()
        if self.directory.resolve().is_relative_to(root) or self.directory.is_symlink():
            raise ControlError('Thư mục controller phải nằm ngoài repository và có quyền riêng.')
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        stat = self.directory.stat()
        if os.name == 'posix' and (stat.st_uid != os.getuid() or stat.st_mode & 0o077):
            raise ControlError('Chỉ tài khoản chạy controller được truy cập thư mục trạng thái (chmod 700).')
        self.path = self.directory / 'controller.sqlite3'
        if self.path.is_symlink() or (self.path.exists() and not self.path.is_file()):
            raise ControlError('State controller phải là file thường.')
        with self.db() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS control (
                  id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL,
                  heartbeat REAL, owner_user INTEGER, owner_chat INTEGER, bot_id INTEGER,
                  offset INTEGER NOT NULL DEFAULT 0
              );
              INSERT OR IGNORE INTO control(id,mode) VALUES (1,'paused');
              CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, action TEXT NOT NULL, scope TEXT NOT NULL, base_sha TEXT NOT NULL,
                  fingerprint TEXT NOT NULL, state TEXT NOT NULL, expires_at REAL NOT NULL,
                  created_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                  claimed_at REAL, run_token TEXT, evidence TEXT NOT NULL DEFAULT '', remote_run_id TEXT,
                  issue INTEGER, announced INTEGER NOT NULL DEFAULT 0, reported INTEGER NOT NULL DEFAULT 0,
                  runner TEXT
              );
              CREATE TABLE IF NOT EXISTS events (
                  id INTEGER PRIMARY KEY, at REAL NOT NULL, code TEXT NOT NULL, job_id TEXT
              );
              CREATE TABLE IF NOT EXISTS telegram_health (
                  id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL DEFAULT 'offline',
                  token_source TEXT, last_poll_at REAL, last_update_at REAL, last_reply_at REAL,
                  command TEXT, outcome TEXT, error_operation TEXT, error_code TEXT, last_error_at REAL
              );
              INSERT OR IGNORE INTO telegram_health(id) VALUES(1);
              CREATE TABLE IF NOT EXISTS progress_reports (
                  id TEXT PRIMARY KEY, task TEXT NOT NULL, sha TEXT NOT NULL, outcome TEXT NOT NULL,
                  detail TEXT NOT NULL, ci_run INTEGER, pairing TEXT NOT NULL, created_at REAL NOT NULL,
                  available_at REAL NOT NULL, delivery TEXT NOT NULL DEFAULT 'queued',
                  attempts INTEGER NOT NULL DEFAULT 0, confirmed_at REAL, error TEXT
              );
              CREATE INDEX IF NOT EXISTS progress_reports_due ON progress_reports(delivery,available_at,created_at);
              CREATE TABLE IF NOT EXISTS ops_watch (
                  project_id INTEGER PRIMARY KEY, last_attempt REAL NOT NULL,
                  report_json TEXT NOT NULL DEFAULT '{}'
              );
              CREATE TABLE IF NOT EXISTS intake (
                  id INTEGER PRIMARY KEY CHECK(id=1), checked_at REAL, outcome TEXT,
                  next_page INTEGER NOT NULL DEFAULT 1
              );
              INSERT OR IGNORE INTO intake(id) VALUES(1);
              CREATE TABLE IF NOT EXISTS reconciliation (
                  id INTEGER PRIMARY KEY CHECK(id=1), issue INTEGER, error TEXT
              );
              INSERT OR IGNORE INTO reconciliation(id) VALUES(1);
              CREATE TABLE IF NOT EXISTS coding_runtime (
                  id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL
              );
              INSERT OR IGNORE INTO coding_runtime(id,name) VALUES(1,'cloud');
            """)
            db.execute('BEGIN IMMEDIATE')
            if not any(row['name']=='runner' for row in db.execute('PRAGMA table_info(jobs)')):
                db.execute('ALTER TABLE jobs ADD COLUMN runner TEXT')
        if os.name == 'posix':
            self.path.chmod(0o600)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def event(db, code, job_id=None):
        db.execute('INSERT INTO events(at,code,job_id) VALUES(?,?,?)', (time.time(), code, job_id))

    def control(self):
        with self.db() as db:
            return dict(db.execute('SELECT * FROM control WHERE id=1').fetchone())

    def pair(self, bot_id, user_id, chat_id, offset):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('''UPDATE control SET mode='paused',owner_user=?,owner_chat=?,bot_id=?,offset=?
                          WHERE id=1''', (user_id, chat_id, bot_id, offset))
            db.execute("""UPDATE jobs SET state='rejected' WHERE state IN ('awaiting_approval','approved','campaign_active','quota_paused')""")
            db.execute('DELETE FROM telegram_health WHERE id=1')
            db.execute('INSERT INTO telegram_health(id,last_update_at) VALUES(1,?)', (time.time(),))
            self.event(db, 'telegram_paired')

    def mode(self, value):
        if value not in MODES:
            raise ControlError('Trạng thái controller không hợp lệ.')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._set_mode(db, value)

    def _set_mode(self, db, value):
        db.execute('UPDATE control SET mode=? WHERE id=1', (value,))
        if value == 'stopped':
            db.execute("""UPDATE jobs SET state='rejected' WHERE state IN ('awaiting_approval','approved','campaign_active','quota_paused')""")
            db.execute("""UPDATE jobs SET state='interrupted',evidence='stopped_during_verification',run_token=NULL
                          WHERE state='running' AND action='verify'""")
        self.event(db, 'mode_' + value)

    def coding_runtime(self):
        with self.db() as db:
            return db.execute('SELECT name FROM coding_runtime WHERE id=1').fetchone()[0]

    def telegram_phase(self):
        with self.db() as db:
            return db.execute('SELECT state FROM telegram_health WHERE id=1').fetchone()[0]

    def enable_local_coding(self, issue=None, base=None, issue_version=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT mode FROM control').fetchone()[0] != 'paused' or db.execute("""SELECT 1 FROM jobs
                WHERE state IN ('running','remote_pending','dispatch_unknown','waiting_ci','review_required') LIMIT 1""").fetchone():
                raise ControlError('Tạm dừng controller và đối soát lượt đang chạy trước khi đổi runtime.')
            if issue is not None:
                latest = db.execute('SELECT * FROM jobs WHERE issue=? ORDER BY rowid DESC LIMIT 1', (issue,)).fetchone()
                now = time.time()
                renewal = (latest and latest['state'] == 'expired' and latest['expires_at'] <= now
                           and latest['runner'] in CHATGPT_RUNNERS and latest['attempts'] == 0
                           and not latest['remote_run_id'])
                old = latest
                if renewal:
                    old = db.execute("""SELECT j.* FROM jobs j JOIN events e ON e.code='local_retry_of:' || j.id
                        WHERE e.job_id=? AND j.action='coding' AND j.issue=? AND j.scope=?""",
                                     (latest['id'], issue, latest['scope'])).fetchone()
                campaign = db.execute("""SELECT * FROM jobs WHERE action='campaign' AND state='campaign_active'
                                          AND expires_at>? ORDER BY created_at DESC LIMIT 1""", (now,)).fetchone()
                if (not old or old['state'] != 'blocked' or old['runner'] not in (None, 'cloud', 'chatgpt')
                        or old['evidence'] != 'coding_workflow_failed' or not re.fullmatch(r'[0-9a-f]{40}', base or '')):
                    raise ControlError('Chỉ chuyển thử lại Issue đã thất bại rõ ràng và còn lượt phục hồi.')
                local_retry = old['runner'] == 'chatgpt'
                if local_retry and old['base_sha'] == base:
                    raise ControlError('Lượt phục hồi local cần phiên bản main mới đã sửa lỗi.')
                scope = json.loads(old['scope'])
                if scope.get('issue_version') != issue_version:
                    raise ControlError('Issue đã đổi so với lượt trước.')
                reuse = (not renewal and not local_retry and campaign
                         and {'number': issue, 'scope': scope} in json.loads(campaign['scope'])['issues'])
                status, expires = ('approved', campaign['expires_at']) if reuse else ('awaiting_approval', now + APPROVAL_SECONDS)
                job_id = secrets.token_hex(16)
                runner = 'chatgpt-retry' if local_retry else 'chatgpt'
                fingerprint = digest([REPOSITORY, 'coding', base, scope, issue, runner])
                db.execute('''INSERT INTO jobs(id,action,scope,base_sha,fingerprint,state,expires_at,created_at,issue,runner)
                              VALUES(?,'coding',?,?,?,?,?,?,?,?)''',
                           (job_id, canonical(scope), base, fingerprint, status, expires, now, issue, runner))
                self.event(db, 'local_retry_of:' + old['id'], job_id)
                self.event(db, 'campaign_issue_approved' if reuse else 'approval_requested', job_id)
            db.execute("UPDATE coding_runtime SET name='chatgpt' WHERE id=1")
            self.event(db, 'coding_runtime_chatgpt')

    def beat(self):
        with self.db() as db:
            db.execute('UPDATE control SET heartbeat=? WHERE id=1', (time.time(),))

    def intake_slot(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE jobs SET state='expired' WHERE expires_at<=? AND state IN ('awaiting_approval','approved')",
                       (time.time(),))
            if db.execute('SELECT mode FROM control').fetchone()['mode'] != 'running' or db.execute('''
                SELECT 1 FROM jobs WHERE state IN ('awaiting_approval','approved','quota_paused','running','remote_pending',
                    'waiting_ci','review_required','dispatch_unknown') LIMIT 1''').fetchone():
                return None
            return db.execute('SELECT next_page FROM intake').fetchone()[0]

    def campaign(self):
        with self.db() as db:
            db.execute("""UPDATE jobs SET state='expired',reported=0
                          WHERE state IN ('campaign_active','campaign_exhausted') AND expires_at<=?""", (time.time(),))
            row = db.execute("SELECT * FROM jobs WHERE action='campaign' ORDER BY created_at DESC LIMIT 1").fetchone()
            return dict(row) if row else None

    def seal_campaign(self, campaign, accepted, evidence):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT mode FROM control").fetchone()[0] != 'running':
                return
            status = 'system_accepted' if accepted else 'campaign_exhausted'
            if db.execute("""UPDATE jobs SET state=?,evidence=?,reported=0 WHERE id=? AND
                              (state='campaign_active' OR (state='campaign_exhausted' AND ?)) AND expires_at>?""",
                          (status, evidence, campaign['id'], accepted, time.time())).rowcount:
                self.event(db, status, campaign['id'])
                if accepted:
                    self._set_mode(db, 'stopped')

    def intake_result(self, outcome, *, next_page=None):
        with self.db() as db:
            db.execute('UPDATE intake SET checked_at=?,outcome=?,next_page=COALESCE(?,next_page) WHERE id=1',
                       (time.time(), outcome, next_page))

    def known_issue(self, issue):
        with self.db() as db:
            return bool(db.execute('SELECT 1 FROM jobs WHERE issue=? LIMIT 1', (issue,)).fetchone())

    @staticmethod
    def _master_task_claim(db, code):
        return db.execute("""SELECT 1 FROM jobs WHERE action='coding' AND json_extract(scope,'$.task_id')=?
            AND state IN ('approved','quota_paused','running','remote_pending','waiting_ci','review_required','dispatch_unknown','reviewed')
            LIMIT 1""", (code,)).fetchone() is not None

    def known_master_task(self, code):
        with self.db() as db:
            return self._master_task_claim(db, code)

    def reconcile_error(self, issue=None):
        with self.db() as db:
            db.execute('UPDATE reconciliation SET issue=?,error=? WHERE id=1',
                       (issue, 'Chưa truy cập hoặc xác minh được lượt GitHub' if issue else None))

    def stop_requested(self, job):
        with self.db() as db:
            return bool(db.execute("SELECT 1 FROM events WHERE code='mode_stopped' AND at>=? LIMIT 1",
                                   (job['claimed_at'],)).fetchone())

    def queue(self, action, base_sha, scope, *, issue=None, intake=False, campaign_id=None):
        if action not in {'verify', 'coding', 'campaign'} or not re.fullmatch(r'[0-9a-f]{40}', base_sha):
            raise ControlError('Cần loại tác vụ đã hỗ trợ và SHA Git đầy đủ.')
        if action == 'coding' and (type(issue) is not int or issue <= 0):
            raise ControlError('Tác vụ coding phải gắn một GitHub Issue.')
        fingerprint = digest([REPOSITORY, action, base_sha, scope, issue])
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            control = db.execute('SELECT mode FROM control').fetchone()
            if control['mode'] == 'stopped':
                raise ControlError('Controller đã dừng. Hãy tiếp tục trước khi thêm công việc.')
            if intake and control['mode'] != 'running':
                raise ControlError('Controller đang tạm dừng nhận Issue.')
            if intake and (previous := db.execute('SELECT * FROM jobs WHERE issue=? LIMIT 1', (issue,)).fetchone()):
                return dict(previous)
            db.execute("UPDATE jobs SET state='expired' WHERE expires_at<=? AND state IN ('awaiting_approval','approved','campaign_active')",
                       (time.time(),))
            if action == 'campaign' and intake:
                previous = db.execute("SELECT * FROM jobs WHERE action='campaign' AND scope=? LIMIT 1",
                                      (canonical(scope),)).fetchone()
                if previous:
                    return dict(previous)
            same = db.execute('SELECT * FROM jobs WHERE fingerprint=? ORDER BY created_at DESC LIMIT 1',
                              (fingerprint,)).fetchone()
            if same:
                can_request_again = same['state'] in {'expired','rejected'} or (
                    action == 'verify' and same['state'] in {'failed','interrupted','stale','blocked'})
                if not can_request_again:
                    return dict(same)
            if issue and db.execute("""SELECT 1 FROM jobs WHERE issue=?
                              AND state NOT IN ('stale','rejected','expired') LIMIT 1""", (issue,)).fetchone():
                raise ControlError('Issue đã có yêu cầu hoạt động hoặc đã dispatch trong controller.')
            for dependency in scope.get('after', []):
                if not db.execute('SELECT 1 FROM jobs WHERE id=?', (dependency,)).fetchone():
                    raise ControlError('Không tìm thấy công việc phụ thuộc.')
            if action == 'campaign' and db.execute("""SELECT 1 FROM jobs WHERE action='campaign'
                         AND state IN ('awaiting_approval','campaign_active')""").fetchone():
                raise ControlError('Đã có đợt đang chạy hoặc chờ duyệt.')
            now = time.time()
            status, expires = 'awaiting_approval', now + APPROVAL_SECONDS
            if campaign_id:
                campaign = db.execute("""SELECT * FROM jobs WHERE id=? AND action='campaign' AND state='campaign_active'
                                        AND expires_at>?""", (campaign_id, now)).fetchone()
                if not campaign or action != 'coding' or not intake:
                    raise ControlError('Phê duyệt đợt không còn hiệu lực.')
                approved = json.loads(campaign['scope'])
                if scope != next((entry['scope'] for entry in approved['issues'] if entry['number'] == issue), None):
                    raise ControlError('Issue ngoài phạm vi đợt đã duyệt.')
                if self._master_task_claim(db, scope['task_id']):
                    raise ControlError('Nhiệm vụ MASTER_TASKS đã được nhận hoặc review.')
                status, expires = 'approved', campaign['expires_at']
            job_id = secrets.token_hex(16)
            db.execute('''INSERT INTO jobs(id,action,scope,base_sha,fingerprint,state,expires_at,created_at,issue)
                          VALUES(?,?,?,?,?,?,?,?,?)''',
                       (job_id, action, canonical(scope), base_sha, fingerprint, status, expires, now, issue))
            self.event(db, 'campaign_issue_approved' if campaign_id else 'approval_requested', job_id)
            return dict(db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone())

    def _decide(self, db, job_id, decision, expected=None):
        job = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
        if (not job or decision not in {'approved', 'rejected'} or job['state'] != 'awaiting_approval'
                or job['expires_at'] <= time.time() or job['announced'] != 1 and expected is None
                or expected is not None and expected != job['fingerprint']):
            return False
        if job['action'] == 'campaign' and decision == 'approved':
            db.execute("UPDATE jobs SET state='campaign_active',expires_at=? WHERE id=?",
                       (time.time() + CAMPAIGN_SECONDS, job_id))
        else:
            db.execute('UPDATE jobs SET state=? WHERE id=?', (decision, job_id))
        self.event(db, decision, job_id)
        return True

    def decide_local(self, job_id, fingerprint, decision):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            return self._decide(db, job_id, decision, fingerprint)

    def telegram(self, update_id, user_id, chat_id, *, mode=None, decision=None):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            control = db.execute('SELECT * FROM control WHERE id=1').fetchone()
            if type(update_id) is not int or update_id < control['offset'] or update_id >= 2**63 - 1:
                return 'duplicate'
            db.execute('UPDATE control SET offset=? WHERE id=1', (update_id + 1,))
            db.execute('UPDATE telegram_health SET last_update_at=? WHERE id=1', (time.time(),))
            if type(user_id) is not int or type(chat_id) is not int or user_id != control['owner_user'] or chat_id != control['owner_chat']:
                return 'denied'
            if mode in MODES:
                self._set_mode(db, mode)
            if decision:
                return 'accepted' if self._decide(db, *decision) else 'expired_or_used'
            return 'accepted'

    def telegram_offset(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT c.offset,COALESCE(h.last_update_at,
                (SELECT max(at) FROM events WHERE code='telegram_paired')) last_update
                FROM control c JOIN telegram_health h ON h.id=c.id WHERE c.id=1''').fetchone()
            if row['offset'] and row['last_update'] is not None and time.time() - row['last_update'] >= TELEGRAM_OFFSET_IDLE:
                db.execute('UPDATE control SET offset=0 WHERE id=1')
                self.event(db, 'telegram_offset_after_idle')
                return 0
            return row['offset']

    def telegram_diagnostic(self, *, phase=None, token_source=None, polled=False, command=None,
                            outcome=None, replied=False, error=None):
        if phase not in {None, 'offline', 'starting', 'polling', 'degraded', 'blocked', 'disabled'}:
            raise ValueError('Invalid Telegram phase')
        if token_source not in {None, 'env', 'keychain', 'prompt'}:
            raise ValueError('Invalid Telegram credential source')
        now = time.time()
        values = {}
        if phase is not None:
            values['state'] = phase
        if token_source is not None or phase in {'offline', 'disabled'}:
            values['token_source'] = token_source
        if polled:
            values['last_poll_at'] = now
        if outcome is not None:
            values.update(command=command, outcome=outcome)
        if replied:
            values['last_reply_at'] = now
        if error:
            values.update(error_operation=error[0], error_code=error[1], last_error_at=now)
        with self.db() as db:
            db.execute('UPDATE telegram_health SET ' + ','.join(f'{key}=?' for key in values) + ' WHERE id=1',
                       tuple(values.values()))

    def pending_notice(self):
        with self.db() as db:
            row = db.execute('''SELECT * FROM jobs WHERE state='awaiting_approval' AND announced=0
                                AND expires_at>? ORDER BY created_at LIMIT 1''', (time.time(),)).fetchone()
            return dict(row) if row else None

    def mark_announced(self, job_id):
        with self.db() as db:
            db.execute('UPDATE jobs SET announced=1 WHERE id=?', (job_id,))

    def claim(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            now = time.time()
            db.execute("""UPDATE jobs SET state='expired' WHERE expires_at<=?
                          AND state IN ('awaiting_approval','approved','quota_paused')""", (now,))
            if db.execute('SELECT mode FROM control').fetchone()['mode'] != 'running':
                return None
            if db.execute("""SELECT 1 FROM jobs WHERE state IN
                             ('running','remote_pending','dispatch_unknown','waiting_ci','review_required') LIMIT 1""").fetchone():
                return None
            count = db.execute("SELECT count(*) FROM events WHERE code='claimed' AND at>?", (now - 86400,)).fetchone()[0]
            if count >= RUN_BUDGET:
                return None
            rows = db.execute("SELECT * FROM jobs WHERE state IN ('approved','quota_paused') ORDER BY created_at")
            row = next((job for job in rows if all(
                db.execute("SELECT 1 FROM jobs WHERE id=? AND state IN ('verified','reviewed')", (dependency,)).fetchone()
                for dependency in json.loads(job['scope']).get('after', [])
            )), None)
            if not row:
                return None
            run_token = secrets.token_hex(16)
            runner = row['runner']
            if row['action'] == 'coding' and runner not in CHATGPT_RUNNERS:
                runner = db.execute('SELECT name FROM coding_runtime WHERE id=1').fetchone()[0]
            evidence = 'local_preparing' if runner in CHATGPT_RUNNERS else row['evidence']
            db.execute("""UPDATE jobs SET state='running',run_token=?,attempts=attempts+1,
                          claimed_at=?,runner=?,evidence=? WHERE id=?""", (run_token, now, runner, evidence, row['id']))
            self.event(db, 'claimed', row['id'])
            return {**dict(row), 'run_token': run_token, 'attempts': row['attempts'] + 1, 'claimed_at': now, 'runner': runner}

    def mark_local_dispatch(self, job):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT mode FROM control').fetchone()[0] != 'running' or db.execute(
                    "SELECT 1 FROM events WHERE code='mode_stopped' AND at>=? LIMIT 1", (job['claimed_at'],)).fetchone():
                return False
            return db.execute("""UPDATE jobs SET evidence='local_dispatch_started' WHERE id=? AND run_token=?
                AND runner IN ('chatgpt','chatgpt-retry') AND state='running' AND evidence='local_preparing' AND expires_at>?""",
                              (job['id'], job['run_token'], time.time())).rowcount == 1

    def pause_for_quota(self, job):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            mode = db.execute('SELECT mode FROM control WHERE id=1').fetchone()[0]
            stopped = mode == 'stopped' or db.execute("SELECT 1 FROM events WHERE code='mode_stopped' AND at>=? LIMIT 1",
                                                      (job['claimed_at'],)).fetchone()
            status = 'interrupted' if stopped else 'quota_paused'
            if db.execute("""UPDATE jobs SET state=?,evidence='chatgpt_usage_limit',run_token=NULL,reported=0
                       WHERE id=? AND run_token=? AND state='running'""", (status, job['id'], job['run_token'])).rowcount:
                self.event(db, status, job['id'])
                if mode == 'running' and not stopped:
                    self._set_mode(db, 'paused')

    def finish(self, job, status, evidence=''):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('''UPDATE jobs SET state=?,evidence=?,run_token=NULL,remote_run_id=? WHERE id=?
                             AND run_token=? AND state='running' ''',
                          (status, evidence, evidence if status == 'remote_pending' else None,
                           job['id'], job['run_token'])).rowcount:
                self.event(db, status, job['id'])

    def remote_job(self):
        with self.db() as db:
            row = db.execute("""SELECT * FROM jobs WHERE state IN
                ('remote_pending','waiting_ci','review_required','dispatch_unknown') ORDER BY created_at LIMIT 1""").fetchone()
            return dict(row) if row else None

    def remote_transition(self, job, status, evidence):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            remote_id = evidence if status == 'remote_pending' else job['remote_run_id']
            if db.execute('UPDATE jobs SET state=?,evidence=?,reported=0,remote_run_id=? WHERE id=? AND state=? AND evidence=?',
                          (status, evidence, remote_id, job['id'], job['state'], job['evidence'])).rowcount:
                self.event(db, status, job['id'])

    def pending_report(self, *, stopped=False):
        with self.db() as db:
            row = db.execute("""SELECT id,action,base_sha,state,evidence,issue FROM jobs
                WHERE reported=0 AND (state NOT IN ('awaiting_approval','approved','campaign_active','running','remote_pending','waiting_ci')
                    OR (state='waiting_ci' AND (evidence LIKE 'github_ci_requires_approval:%'
                                             OR evidence LIKE 'candidate_ci_dispatch_unconfirmed:%')))
                AND (?=0 OR state='system_accepted') ORDER BY created_at LIMIT 1""", (stopped,)).fetchone()
            return dict(row) if row else None

    def mark_reported(self, job):
        with self.db() as db:
            db.execute('UPDATE jobs SET reported=1 WHERE id=? AND state=? AND evidence=?',
                       (job['id'],job['state'],job['evidence']))

    def recover(self):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""UPDATE progress_reports SET delivery='unknown',error='interrupted_after_claim'
                          WHERE delivery='sending'""")
            jobs = db.execute("SELECT * FROM jobs WHERE state='running'").fetchall()
            for job in jobs:
                if job['runner'] in CHATGPT_RUNNERS and job['evidence'] == 'local_preparing':
                    stopped = db.execute("SELECT 1 FROM events WHERE code='mode_stopped' AND at>=? LIMIT 1",
                                         (job['claimed_at'],)).fetchone()
                    status = 'interrupted' if stopped or job['expires_at'] <= time.time() else 'approved'
                    if status == 'approved' and db.execute('SELECT mode FROM control').fetchone()[0] == 'running':
                        self._set_mode(db, 'paused')
                elif job['action'] == 'coding':
                    status = 'dispatch_unknown'
                elif job['attempts'] < 2 and job['expires_at'] > time.time():
                    status = 'approved'
                else:
                    status = 'interrupted'
                db.execute('UPDATE jobs SET state=?,run_token=NULL WHERE id=?', (status, job['id']))
                self.event(db, 'recovered_' + status, job['id'])

    def status(self):
        with self.db() as db:
            db.execute('BEGIN')
            row = db.execute('SELECT mode,heartbeat FROM control WHERE id=1').fetchone()
            counts = {item['state']: item['total'] for item in db.execute('''SELECT state,count(*) total FROM jobs
                GROUP BY state''')}
            def jobs(where='1', limit=6):
                return [dict(item) for item in db.execute('''SELECT id,action,base_sha,state,evidence,issue
                    FROM jobs WHERE ''' + where + ' ORDER BY created_at DESC LIMIT ?', (limit,))]
            last_verification = jobs("action='verify' AND state IN ('verified','blocked','failed','interrupted','stale')", 1)
            telegram = dict(db.execute('SELECT * FROM telegram_health WHERE id=1').fetchone())
            telegram.pop('id')
            telegram['paired'] = bool(db.execute('SELECT bot_id FROM control WHERE id=1').fetchone()[0])
            telegram['offset'] = db.execute('SELECT offset FROM control WHERE id=1').fetchone()[0]
            watch = db.execute('SELECT report_json FROM ops_watch ORDER BY last_attempt DESC LIMIT 1').fetchone()
            return {**dict(row), 'counts': counts, 'recent': jobs(), 'telegram': telegram,
                    'coding_runtime': db.execute('SELECT name FROM coding_runtime WHERE id=1').fetchone()[0],
                    'ops_watch': json.loads(watch[0]) if watch else {},
                    'active': jobs("state NOT IN ('verified','reviewed','expired','rejected','campaign_exhausted','system_accepted')"),
                    'problems': jobs("state IN ('blocked','failed','stale','interrupted','dispatch_unknown')", 3),
                    'last_verification': last_verification[0] if last_verification else None,
                    'intake': dict(db.execute('SELECT checked_at,outcome FROM intake').fetchone()),
                    'reconciliation': dict(db.execute('SELECT issue,error FROM reconciliation').fetchone())}


@contextmanager
def controller_lock(state):
    if os.name != 'posix':
        raise ControlError('Tiến trình nền controller hiện hỗ trợ macOS và POSIX.')
    import fcntl
    fd = os.open(state.directory / 'controller.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ControlError('Controller đang chạy trong một tiến trình khác.') from None
        yield
