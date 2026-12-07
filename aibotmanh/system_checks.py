"""Deterministic runtime observer. No model, shell, network or business-data repair."""

import hashlib
import json
from pathlib import Path
import secrets
import time

from fastapi import HTTPException

from aibotmanh.ai_connections import status as ai_connection_status
from aibotmanh.openclaw import status_settings as openclaw_status
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import DATABASE_ERRORS, SCHEMA_VERSION, connect, insertion_order, is_postgres, schema_version
from aibotmanh.tasks import project_exists

COOLDOWN_SECONDS = 30
ROW_LIMIT = 100
BYTE_LIMIT = 8_000_000


def inspect_project(path: Path, project_id: int):
    checks = []
    started = time.monotonic()
    report = {'agent': 'system_auditor', 'version': '1', 'mode': 'deterministic_read_only',
              'project_id': project_id, 'checks': checks,
              'coverage': {'record_limit_per_content_table': ROW_LIMIT, 'byte_limit': BYTE_LIMIT,
                           'sql_time_limit_seconds': 2, 'truncated_tables': []},
              'limitations': ['Không thay thế pentest hoặc code review.',
                  'Đọc snapshot database trong lúc kiểm, không gọi model hay chạy shell.',
                  'Pattern scan không phát hiện mọi secret; không chứng minh chất lượng AI/SEO.']}
    def add(code, count, severity='warning'):
        checks.append({'code': code, 'status': severity if count else 'passed', 'count': count})
    try:
        with connect(path, read_only=True) as db:
            if not is_postgres(db):
                db.set_progress_handler(lambda: int(time.monotonic()-started > 2), 1000)
            order = insertion_order(db)
            project_exists(db, project_id)
            add('schema_version_mismatch',int(schema_version(db)!=SCHEMA_VERSION),'error')
            def count(sql, params=None):
                return db.execute(sql,params if params is not None else (project_id,)).fetchone()[0]
            add('expired_worker_leases',count("SELECT count(*) FROM jobs WHERE project_id=? AND status='running' AND (lease_until IS NULL OR lease_until<=?)",(project_id,time.time())))
            add('worker_task_fence_mismatch',count("""SELECT count(*) FROM jobs j LEFT JOIN tasks t
                ON t.id=j.task_id AND t.project_id=j.project_id WHERE j.project_id=? AND j.status='running'
                AND (t.id IS NULL OR t.status<>'running' OR t.run_token IS NULL OR j.attempt_token IS NULL OR t.run_token<>j.attempt_token)"""),'error')
            add('stalled_synchronous_runs',count("""SELECT count(*) FROM tasks t WHERE project_id=? AND status='running'
                AND (started_at IS NULL OR started_at<=?) AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.task_id=t.id AND j.project_id=t.project_id AND j.status='running')""",(project_id,time.time()-300)))
            add('blocked_jobs',count("SELECT count(*) FROM jobs WHERE project_id=? AND status='blocked'"))
            add('coding_dispatch_requires_reconciliation',count("SELECT count(*) FROM coding_runs WHERE project_id=? AND (status='dispatch_unknown' OR (status IN ('preparing','dispatching') AND updated_at<=?))",(project_id,time.time()-300)))
            add('expired_research_leases',count("SELECT count(*) FROM research_runs WHERE project_id=? AND status='running' AND lease_until<=?",(project_id,time.time())))
            add('public_request_budget_exhausted',int(count('SELECT count(*) FROM research_requests WHERE project_id=? AND dispatched_at>?',(project_id,time.time()-3600))>=40))
            add('unknown_model_usage',
                count("SELECT count(*) FROM usage_reservations WHERE project_id=? AND state='unknown'")
                + count("SELECT count(*) FROM chat_usage WHERE project_id=? AND state='unknown'"))
            add('stale_chat_reservations',
                count("SELECT count(*) FROM chat_usage WHERE project_id=? AND state='reserved' AND (dispatched_at IS NULL OR dispatched_at<=?)", (project_id, time.time() - 300)))
            limits=db.execute('SELECT request_limit,output_token_limit FROM project_budgets WHERE project_id=?',(project_id,)).fetchone()
            limits=tuple(limits) if limits else (100,200000)
            usage=db.execute("""SELECT count(*),COALESCE(sum(COALESCE(actual_output_tokens,max_output_tokens)),0) FROM (
                SELECT max_output_tokens,actual_output_tokens FROM usage_reservations WHERE project_id=? AND state<>'released'
                UNION ALL
                SELECT max_output_tokens,actual_output_tokens FROM chat_usage WHERE project_id=? AND state<>'released'
            )""",(project_id,project_id)).fetchone()
            add('budget_at_or_over_limit',int(any(value>=limit for value,limit in zip(usage,limits))))
            add('knowledge_current_version_missing',count("""SELECT count(*) FROM knowledge_items k LEFT JOIN knowledge_versions v
                ON v.id=k.current_version AND v.item_id=k.id AND v.project_id=k.project_id WHERE k.project_id=? AND v.id IS NULL"""),'error')
            add('expired_confirmed_knowledge',count("SELECT count(*) FROM knowledge_items WHERE project_id=? AND status='confirmed' AND expires_at<=?",(project_id,time.time())))
            gateway = openclaw_status(db, project_id)
            if gateway['enabled']:
                model_configured = bool(gateway['agent_id'] and gateway['model'] and gateway['token_configured'])
            else:
                model_configured = ai_connection_status(path, project_id)['configured']
            add('model_not_configured', int(not model_configured))
            scanned_bytes=0
            sensitive_count=integrity_count=invalid_count=0
            sources={
                'projects': ('SELECT name,description FROM projects WHERE id=?',(project_id,)),
                'memory': ('SELECT content FROM memory WHERE project_id=? ORDER BY id DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'tasks': ('SELECT request,result FROM tasks WHERE project_id=? ORDER BY id DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'coding_runs': ('SELECT instruction,paths_json FROM coding_runs WHERE project_id=? ORDER BY created_at DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'approvals': (f'SELECT destination FROM approvals WHERE project_id=? ORDER BY {order} DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'knowledge_items': (f'SELECT title,attestation FROM knowledge_items WHERE project_id=? ORDER BY {order} DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'research_settings': ('SELECT hosts_json,attestation FROM research_settings WHERE project_id=?',(project_id,)),
                'research_runs': ('SELECT report_json FROM research_runs WHERE project_id=? ORDER BY started_at DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'chat_messages': ('SELECT content FROM chat_messages WHERE project_id=? ORDER BY id DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'task_reviews': ('''SELECT r.feedback FROM task_reviews r JOIN tasks t ON t.id=r.task_id
                    WHERE t.project_id=? ORDER BY r.id DESC LIMIT ?''',(project_id,ROW_LIMIT+1)),
                'artifact_versions': (f'SELECT content,content_hash FROM artifact_versions WHERE project_id=? ORDER BY {order} DESC LIMIT ?',(project_id,ROW_LIMIT+1)),
                'knowledge_versions': (f'SELECT content,content_hash,source_label,source_url FROM knowledge_versions WHERE project_id=? ORDER BY {order} DESC LIMIT ?',(project_id,ROW_LIMIT+1))}
            for table,(sql,params) in sources.items():
                for index,row in enumerate(db.execute(sql,params)):
                    if index>=ROW_LIMIT or scanned_bytes>=BYTE_LIMIT or time.monotonic()-started>2:
                        report['coverage']['truncated_tables'].append(table)
                        break
                    if any(value is not None and not isinstance(value,str) for value in row):
                        invalid_count+=1
                        continue
                    text='\n'.join(value for key,value in dict(row).items() if key!='content_hash' and value is not None)
                    scanned_bytes+=len(text.encode())
                    if scanned_bytes>BYTE_LIMIT:
                        if table not in report['coverage']['truncated_tables']:
                            report['coverage']['truncated_tables'].append(table)
                        break
                    try:
                        reject_secrets(text)
                    except HTTPException:
                        sensitive_count+=1
                    if 'content_hash' in row.keys() and hashlib.sha256(row['content'].encode()).hexdigest()!=row['content_hash']:
                        integrity_count+=1
            report['coverage']['scanned_bytes']=min(scanned_bytes,BYTE_LIMIT)
            add('stored_sensitive_content',sensitive_count,'error')
            add('snapshot_hash_mismatch',integrity_count,'error')
            add('invalid_stored_content_type',invalid_count,'error')
            if invalid_count:
                checks.append({'code':'content_type_scan_incomplete','status':'unknown','count':None})
            if report['coverage']['truncated_tables']:
                checks.append({'code':'content_scan_incomplete','status':'unknown','count':None})
    except DATABASE_ERRORS:
        checks.append({'code':'database_check_incomplete','status':'unknown','count':None})
    report['status']='attention' if any(c['status'] in ('error','warning') for c in checks) else 'incomplete' if any(c['status']=='unknown' for c in checks) else 'ok'
    report['coverage']['complete']=not any(c['status']=='unknown' for c in checks)
    return report


class SystemCheckService:
    def __init__(self,path:Path):
        self.path=path

    def run(self,project_id, *, runtime_instance=None):
        check_id=secrets.token_hex(16)
        now=time.time()
        provenance = {} if runtime_instance is None else {'runtime_instance': runtime_instance}
        try:
            with connect(self.path) as db:
                db.execute('BEGIN IMMEDIATE')
                project_exists(db,project_id)
                latest=db.execute('SELECT created_at FROM system_check_reports WHERE project_id=? ORDER BY created_at DESC LIMIT 1',(project_id,)).fetchone()
                if latest and now-latest[0]<COOLDOWN_SECONDS:
                    raise HTTPException(429,'Wait 30 seconds between system checks',headers={'Retry-After':'30'})
                db.execute("INSERT INTO system_check_reports VALUES(?,?,?,'running',?)",
                           (check_id,project_id,now,json.dumps(provenance)))
            report=inspect_project(self.path,project_id)
            with connect(self.path) as db:
                db.execute('UPDATE system_check_reports SET status=?,report_json=? WHERE id=? AND project_id=?',
                    (report['status'],json.dumps({**provenance, **report},ensure_ascii=False),check_id,project_id))
            return {'id':check_id,'created_at':now,**report}
        except DATABASE_ERRORS:
            raise HTTPException(503,'System check storage unavailable') from None


def reports(path,project_id,limit=20, *, runtime_instance=None):
    with connect(path) as db:
        project_exists(db,project_id)
        result=[]
        if runtime_instance is None:
            rows = db.execute('SELECT * FROM system_check_reports WHERE project_id=? ORDER BY created_at DESC LIMIT ?',
                              (project_id, limit))
        else:
            # The serialized runtime provenance is the first key. Standalone and legacy records have none.
            context = json.dumps({'runtime_instance': runtime_instance})[:-1]
            rows = db.execute('''SELECT * FROM system_check_reports WHERE project_id=? AND substr(report_json,1,?)=?
                               ORDER BY created_at DESC LIMIT ?''', (project_id, len(context), context, limit))
        for row in rows:
            interrupted=row['status']=='running' and time.time()-row['created_at']>60
            report = ({'checks':[{'code':'check_process_interrupted','status':'unknown','count':None}]}
                      if interrupted else json.loads(row['report_json']))
            report.pop('runtime_instance', None)
            result.append({'id':row['id'],'created_at':row['created_at'],
                           'status':'incomplete' if interrupted else row['status'], 'report':report})
        return result
