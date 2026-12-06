"""Owner-triggered coding workflow adapter. Never executes generated code on host."""

import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request

from fastapi import HTTPException
from aibotmanh.coding_contract import REPOSITORY,WORKFLOW,controller_issue_keys,request_data,safe_path
from aibotmanh.providers import NoRedirect
from aibotmanh.queue import is_paused
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import connect
from aibotmanh.tasks import project_exists


class GithubCodingError(Exception):
    pass


class GithubCoding:
    """Replaceable external-worker adapter; all endpoints fixed to official repo."""
    def request(self,method,path,body=None):
        token=os.getenv('CODING_GITHUB_TOKEN','')
        if not token:raise GithubCodingError('github_credential_missing')
        if not re.fullmatch(r'(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{25,}',token):raise GithubCodingError('github_credential_format_invalid')
        owner=os.getenv('APP_TOKEN','')
        if len(owner)>=16 and owner in token:raise GithubCodingError('workspace_token_is_not_github_credential')
        if not path.startswith('/') or '..' in path:raise GithubCodingError('invalid_remote_path')
        request=urllib.request.Request('https://api.github.com/repos/'+REPOSITORY+path,
            data=None if body is None else json.dumps(body).encode(),method=method,
            headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','Content-Type':'application/json','User-Agent':'AIBotManh-Coding/1','X-GitHub-Api-Version':'2022-11-28'})
        try:
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
            with opener.open(request,timeout=20) as response:raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError()
            return json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            status=error.code;error.close()
            raise GithubCodingError('github_http_'+str(status)) from None
        except Exception:
            raise GithubCodingError('github_request_outcome_unknown') from None


def settings(db,project_id):
    row=db.execute('SELECT enabled,daily_limit FROM coding_settings WHERE project_id=?',(project_id,)).fetchone()
    return {'enabled':bool(row['enabled']) if row else False,'daily_limit':row['daily_limit'] if row else 3,
        'repository':REPOSITORY,'base_branch':'main','workflow':WORKFLOW,
        'credential_configured':bool(os.getenv('CODING_GITHUB_TOKEN')),
        'execution':'github_hosted_codex','merge_or_deploy':False,
        'supported_providers':['vilao','openai'],'default_provider':'vilao',
        'usage_status':'external_runner_usage_unknown_not_zero'}


class CodingService:
    def __init__(self,path,remote=None):self.path=path;self.remote=remote or GithubCoding()

    def configure(self,project_id,enabled,daily_limit):
        with connect(self.path) as db:
            project_exists(db,project_id)
            db.execute('INSERT INTO coding_settings VALUES(?,?,?) ON CONFLICT(project_id) DO UPDATE SET enabled=excluded.enabled,daily_limit=excluded.daily_limit',(project_id,int(enabled),daily_limit))
            return settings(db,project_id)

    def create(self,project_id,instruction,paths,key, *, expected_base=None, local_result=None):
        reject_secrets(instruction+'\n'+'\n'.join(paths)+'\n'+(key or ''))
        try:
            request_data({'request_id':'0'*32,'base_sha':'0'*40,'instruction':instruction,'paths':paths})
        except ValueError:raise HTTPException(422,'Coding paths must be exact allowed source files; workflow/config/secret/controller files are protected') from None
        if not key or not 1<=len(key)<=128:raise HTTPException(422,'Idempotency-Key is required')
        import_match = re.fullmatch(r'dev-controller:issue:([1-9][0-9]{0,9})(:local(?::retry)?)?', key)
        if local_result is not None:
            if not import_match or not import_match[2] or not expected_base or len(local_result.encode())>24000:
                raise HTTPException(422,'Local proposals require the project Issue key and exact base')
            reject_secrets(local_result)
        elif import_match and import_match[2]:
            raise HTTPException(422,'Local issue requests require a local proposal')
        import hashlib
        identity = [instruction, paths] if expected_base is None else [instruction, paths, expected_base]
        if local_result is not None:identity.append(local_result)
        payload_hash=hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()
        run_id=secrets.token_hex(16);now=time.time()
        previous_attempt = None
        with connect(self.path) as db:
            db.execute('BEGIN IMMEDIATE');project_exists(db,project_id)
            if key.startswith('dev-controller:'):
                if not import_match or expected_base is None:
                    raise HTTPException(422,'A controller request needs its issue key and approved base SHA')
                issue_keys = controller_issue_keys(import_match[1])
                if db.execute('SELECT 1 FROM coding_runs WHERE idempotency_key IN (?,?,?) AND project_id<>?',
                              (*issue_keys,project_id)).fetchone():
                    raise HTTPException(409,'Development Controller Issue already belongs to another project')
                if db.execute('SELECT 1 FROM issue_bridge_receipts WHERE issue_number=?',
                              (int(import_match[1]),)).fetchone():
                    raise HTTPException(409,'GitHub Issue was already claimed by Local Bridge')
                if local_result is not None:
                    retry = key == issue_keys[2]
                    previous_attempt = db.execute('SELECT * FROM coding_runs WHERE idempotency_key=?',
                                                  (issue_keys[1 if retry else 0],)).fetchone()
                    if retry and (not previous_attempt or previous_attempt['base_sha'] == expected_base):
                        raise HTTPException(409,'Local retry requires the prior local attempt and a newly approved base')
                    if previous_attempt and (previous_attempt['status'] != 'failure' or previous_attempt['instruction'] != instruction
                                             or json.loads(previous_attempt['paths_json']) != paths):
                        raise HTTPException(409,'Prior attempt is not a confirmed failure with the same scope')
                elif db.execute('SELECT 1 FROM coding_runs WHERE idempotency_key IN (?,?)',issue_keys[1:]).fetchone():
                    raise HTTPException(409,'GitHub Issue already belongs to the local coding runtime')
            existing=db.execute('SELECT * FROM coding_runs WHERE project_id=? AND idempotency_key=?',(project_id,key)).fetchone()
            if existing:
                if existing['payload_hash']!=payload_hash:raise HTTPException(409,'Idempotency key reused with different coding request')
                return self.public(existing)
            active = db.execute("""SELECT 1 FROM coding_runs WHERE status IN
                  ('preparing','dispatching','dispatched','dispatch_unknown','queued','in_progress','waiting','pending','requested')
                  AND (?=1 OR idempotency_key LIKE 'dev-controller:%') LIMIT 1""", (int(expected_base is not None),)).fetchone()
            if active:
                raise HTTPException(409, 'An active Development Controller or Coding Agent run already exists')
            config=settings(db,project_id)
            if not config['enabled']:raise HTTPException(403,'Coding is disabled; owner must explicitly enable it')
            if not config['credential_configured']:raise HTTPException(503,'Configure CODING_GITHUB_TOKEN outside repository; GitHub Actions also needs its API secret/model variable')
            if is_paused(db,project_id):raise HTTPException(409,'Project is paused')
            count=db.execute('SELECT count(*) FROM coding_runs WHERE project_id=? AND created_at>?',(project_id,now-86400)).fetchone()[0]
            if count>=config['daily_limit']:raise HTTPException(402,'Coding request limit exhausted for rolling 24 hours')
            db.execute("INSERT INTO coding_runs(id,project_id,instruction,paths_json,idempotency_key,payload_hash,status,created_at,updated_at) VALUES(?,?,?,?,?,?,'preparing',?,?)",(run_id,project_id,instruction,json.dumps(paths),key,payload_hash,now,now))
        dispatched=False
        try:
            if previous_attempt:
                self._check_unpublished_failure(previous_attempt)
            branch=self.remote.request('GET','/branches/main')
            base_sha=branch['commit']['sha']
            if expected_base is not None and base_sha != expected_base:
                self._update(run_id,project_id,'blocked_ref_changed')
                return self.get(run_id,project_id)
            payload=request_data({'request_id':run_id,'base_sha':base_sha,'instruction':instruction,'paths':paths})
            with connect(self.path) as db:
                db.execute('BEGIN IMMEDIATE')
                if not settings(db,project_id)['enabled'] or is_paused(db,project_id):raise GithubCodingError('coding_disabled_before_dispatch')
                db.execute("UPDATE coding_runs SET status='dispatching',base_sha=?,updated_at=? WHERE id=? AND project_id=?",(base_sha,time.time(),run_id,project_id))
            dispatched=True
            inputs={'request_id':run_id,'base_sha':base_sha,'instruction':instruction,'paths':json.dumps(paths)}
            if local_result is not None:inputs['local_result']=local_result
            self.remote.request('POST','/actions/workflows/'+WORKFLOW+'/dispatches',{'ref':'main','inputs':inputs})
            self._update(run_id,project_id,'dispatched')
        except (GithubCodingError,ValueError,KeyError,TypeError):
            # A timed-out POST may already have created a paid run. Never replay it.
            self._update(run_id,project_id,'dispatch_unknown' if dispatched else 'blocked')
        return self.get(run_id,project_id)

    def _check_unpublished_failure(self, prior):
        try:
            receipt = self.refresh(prior['id'], prior['project_id'])
        except HTTPException:
            raise GithubCodingError('prior_failure_unconfirmed') from None
        remote = receipt.get('remote', {})
        run_id = remote.get('workflow_run_id')
        if receipt['status'] != 'failure' or type(run_id) is not int or remote.get('pull_request_url'):
            raise GithubCodingError('prior_failure_unconfirmed')
        jobs = self.remote.request('GET',f'/actions/runs/{run_id}/jobs?per_page=100')['jobs']
        publisher = [item for item in jobs if item.get('name')=='publish']
        if len(publisher)!=1 or publisher[0].get('conclusion')!='skipped':
            raise GithubCodingError('prior_publish_not_excluded')
        try:
            self.remote.request('GET','/git/ref/heads/bot/coding-'+prior['id'])
        except GithubCodingError as error:
            if str(error)=='github_http_404':return
            raise
        raise GithubCodingError('prior_branch_exists')

    def _update(self,run_id,project_id,status,**fields):
        with connect(self.path) as db:
            db.execute('UPDATE coding_runs SET status=?,updated_at=?,remote_json=? WHERE id=? AND project_id=?',
                (status,time.time(),json.dumps(fields),run_id,project_id))

    def public(self,row):
        return {'id':row['id'],'project_id':row['project_id'],'instruction':row['instruction'],'paths':json.loads(row['paths_json']),
            'base_sha':row['base_sha'],'status':row['status'],'created_at':row['created_at'],'updated_at':row['updated_at'],
            'remote':json.loads(row['remote_json']),'repository':REPOSITORY,'branch':'bot/coding-'+row['id'],
            'usage_status':'unknown_external_runner','auto_merge':False}

    def get(self,run_id,project_id):
        with connect(self.path) as db:
            row=db.execute('SELECT * FROM coding_runs WHERE id=? AND project_id=?',(run_id,project_id)).fetchone()
            if not row:raise HTTPException(404,'Coding run not found in project')
            return self.public(row)

    def controller_issue(self, issue, project_id, *, local=False, retry=False):
        if retry and not local:
            raise HTTPException(422, 'Retry receipts belong to the local runtime')
        key = controller_issue_keys(issue)[2 if retry else int(local)]
        with connect(self.path) as db:
            row = db.execute('SELECT * FROM coding_runs WHERE project_id=? AND idempotency_key=?',
                             (project_id, key)).fetchone()
            if not row:
                raise HTTPException(404, 'No Development Controller receipt for this Issue in the project')
            return self.public(row)

    def refresh(self,run_id,project_id):
        run=self.get(run_id,project_id)
        try:
            runs=self.remote.request('GET','/actions/workflows/'+WORKFLOW+'/runs?event=workflow_dispatch&branch=main&per_page=30')['workflow_runs']
            match=next((row for row in runs if row.get('display_title')=='coding:'+run_id),None)
            if not match:return run
            remote_id=match['id']
            if not isinstance(remote_id,int) or isinstance(remote_id,bool) or remote_id<=0:raise ValueError()
            status=match['status'] if match['status'] in ('queued','in_progress','waiting','pending','requested') else match.get('conclusion','unknown')
            if match.get('head_sha')!=run['base_sha']:status='blocked_ref_changed'
            pr_url=None
            receipt={}
            if status in ('success','failure','cancelled'):
                workflow_conclusion=status
                prs=self.remote.request('GET','/pulls?state=all&head=lexuanmanh3:bot/coding-'+run_id)
                pr=next((pr for pr in prs if pr.get('head',{}).get('ref')=='bot/coding-'+run_id and pr.get('head',{}).get('repo',{}).get('full_name')==REPOSITORY and pr.get('base',{}).get('ref')=='main'),None)
                if pr and isinstance(pr.get('number'),int) and not isinstance(pr['number'],bool):
                    pr_url='https://github.com/'+REPOSITORY+'/pull/'+str(pr['number'])
                    receipt={'pull_request_state':pr.get('state'),'draft':bool(pr.get('draft')),'merged':bool(pr.get('merged_at')),
                        'current_pr_head_sha':pr.get('head',{}).get('sha'), 'workflow_conclusion':workflow_conclusion,
                        'validation_scope':'Historical workflow receipt; later PR changes are not revalidated by this adapter'}
                    status='pr_merged' if receipt['merged'] else 'pr_closed' if pr.get('state')=='closed' else 'draft_pr_ready' if pr.get('draft') else 'pr_open'
                elif status=='success':status='completed_without_pr'
            self._update(run_id,project_id,status,workflow_run_id=remote_id,workflow_url='https://github.com/'+REPOSITORY+'/actions/runs/'+str(remote_id),pull_request_url=pr_url,**receipt)
            return self.get(run_id,project_id)
        except (GithubCodingError,ValueError,KeyError,TypeError):
            raise HTTPException(502,'Could not verify GitHub coding state; existing state preserved, no retry dispatched') from None
