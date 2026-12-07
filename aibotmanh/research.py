"""Persisted public crawl reports. Analytics/search metrics stay explicitly unavailable."""

import json
from pathlib import Path
import secrets
import time

from fastapi import HTTPException

from aibotmanh.crawler import CrawlError, PublicCrawler, host_name, normalize_url
from aibotmanh.queue import is_paused
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists


LEASE_EXPIRED_REASON = 'lease_expired_no_automatic_retry'


def settings(db,project_id):
    row=db.execute('SELECT * FROM research_settings WHERE project_id=?',(project_id,)).fetchone()
    return {'enabled':False,'hosts':[],'status':'blocked_no_confirmed_domains'} if not row else {
        'enabled':bool(row['enabled']),'hosts':json.loads(row['hosts_json']),'version':row['version'],
        'status':'enabled' if row['enabled'] else 'disabled'}


class ResearchService:
    def __init__(self,path:Path):self.path=path

    def configure(self,project_id,value):
        reject_secrets(value.attestation+'\n'+'\n'.join(value.hosts))
        try:hosts=sorted(set(host_name(host) for host in value.hosts))
        except CrawlError:
            raise HTTPException(422,'Use exact public ASCII domains without schemes, paths, ports or wildcards') from None
        with connect(self.path) as db:
            project_exists(db,project_id)
            db.execute('INSERT INTO research_settings VALUES(?,?,?,?,?) ON CONFLICT(project_id) DO UPDATE SET version=excluded.version,hosts_json=excluded.hosts_json,enabled=excluded.enabled,attestation=excluded.attestation',
                (project_id,secrets.token_hex(16),json.dumps(hosts),int(value.enabled),value.attestation))
            return settings(db,project_id)

    def run(self,project_id,urls):
        now=time.time();run_id=secrets.token_hex(16)
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');project_exists(db,project_id)
            policy=settings(db,project_id)
            if not policy['enabled']:raise HTTPException(503,'Public crawl requires owner-confirmed enabled domains')
            if is_paused(db,project_id):raise HTTPException(409,'Project is paused')
            try:urls=list(dict.fromkeys(normalize_url(url,policy['hosts']) for url in urls))
            except (CrawlError,HTTPException):raise HTTPException(422,'URL is not allowed by the project crawl policy') from None
            active=db.execute("SELECT 1 FROM research_runs WHERE project_id=? AND status='running' AND lease_until>?",(project_id,now)).fetchone()
            if active:raise HTTPException(409,'A research run is already active')
            previous=db.execute('SELECT started_at FROM research_runs WHERE project_id=? ORDER BY started_at DESC LIMIT 1',(project_id,)).fetchone()
            if previous and now-previous[0]<30:raise HTTPException(429,'Wait 30 seconds between research runs',headers={'Retry-After':'30'})
            db.execute("UPDATE research_runs SET status='blocked',report_json=? WHERE project_id=? AND status='running' AND lease_until<=?",(json.dumps({'reason':LEASE_EXPIRED_REASON}),project_id,now))
            db.execute("INSERT INTO research_runs VALUES(?,?,?,'running',?,?,'{}')",(run_id,project_id,policy['version'],now,now+180))

        def dispatch():
            with connect(self.path) as db:
                db.execute('BEGIN IMMEDIATE')
                current=settings(db,project_id)
                running=db.execute("SELECT 1 FROM research_runs WHERE id=? AND project_id=? AND status='running' AND lease_until>?",(run_id,project_id,time.time())).fetchone()
                if not running or not current['enabled'] or current.get('version')!=policy['version'] or is_paused(db,project_id):
                    raise CrawlError('run_or_policy_no_longer_authorized')
                used=db.execute('SELECT count(*) FROM research_requests WHERE project_id=? AND dispatched_at>?',(project_id,time.time()-3600)).fetchone()[0]
                if used>=40:raise CrawlError('hourly_request_budget_exhausted')
                db.execute('INSERT INTO research_requests(project_id,run_id,dispatched_at) VALUES(?,?,?)',(project_id,run_id,time.time()))
        crawler=PublicCrawler(policy['hosts'],dispatch)
        pages=[];errors=[]
        for url in urls:
            try:pages.append(crawler.page(url))
            except CrawlError as error:errors.append({'url':url,'code':error.code})
            except HTTPException:errors.append({'url':url,'code':'sensitive_content_blocked'})
            except Exception:errors.append({'url':url,'code':'crawl_failed_sanitized'})
        report={'kind':'public_crawl_evidence','pages':pages,'errors':errors,
            'metrics':{name:{'status':'blocked','reason':'Adapter/credentials/property not configured; no metrics fetched'} for name in ('gsc','ga4','serp')},
            'limitations':['Chỉ HTML/text công khai từ các URL được cung cấp; không JavaScript hoặc tìm kiếm toàn web.',
                'Nguồn đã fetch chưa được owner xác nhận và không tự vào Knowledge.',
                'Không có ranking/traffic, strategy hoặc cam kết kết quả SEO.']}
        status='completed' if not errors else 'partial' if pages else 'blocked'
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE')
            current=settings(db,project_id)
            authorized=current['enabled'] and current.get('version')==policy['version'] and not is_paused(db,project_id)
            updated=db.execute("UPDATE research_runs SET status=?,report_json=? WHERE id=? AND project_id=? AND status='running' AND lease_until>?",(status,json.dumps(report,ensure_ascii=False),run_id,project_id,time.time())).rowcount if authorized else 0
            if not updated:
                db.execute("UPDATE research_runs SET status='blocked',report_json=? WHERE id=? AND project_id=? AND status='running'",(json.dumps({'reason':'completion_fenced_policy_or_lease_changed'}),run_id,project_id))
        if not updated:
            raise HTTPException(409,'Research result discarded because policy or run lease changed')
        return {'id':run_id,'project_id':project_id,'status':status,'started_at':now,'report':report}


def reports(db, project_id, limit=20):
    rows = db.execute('SELECT id,status,started_at,report_json,lease_until FROM research_runs '
                      'WHERE project_id=? ORDER BY started_at DESC LIMIT ?', (project_id, limit))
    now = time.time()
    listed = []
    for row in rows:
        status = row['status']
        report = json.loads(row['report_json'])
        if status == 'running' and row['lease_until'] <= now:
            status = 'blocked'
            report['reason'] = LEASE_EXPIRED_REASON
        listed.append({'id': row['id'], 'status': status, 'started_at': row['started_at'], 'report': report})
    return listed
