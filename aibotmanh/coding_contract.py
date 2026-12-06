"""Standard-library-only boundary shared by API and trusted GitHub controller."""

import hashlib
import json
from pathlib import PurePosixPath
import re

REPOSITORY='lexuanmanh3/aibotmanh'
WORKFLOW='coding-agent.yml'
CONTROLLER_LABEL='aibotmanh-controller-ready'
MAX_RESULT_BYTES=24000
DENY_NAMES={'agents.md','agents.override.md','skill.md','__init__.py'}
DENY_PREFIXES=('aibotmanh/coding','aibotmanh/dev_','scripts/','.github/','.agents/','data/','backups/')
SECRET_PATTERNS=[r'\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}',r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
                 r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',r'\b(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{25,}',
                 r'\b[0-9]{6,16}:[A-Za-z0-9_-]{30,100}\b']


def controller_issue_keys(issue):
    key = f'dev-controller:issue:{issue}'
    return key, key + ':local', key + ':local:retry'


def safe_text(value):
    if not isinstance(value,str) or any(re.search(pattern,value) for pattern in SECRET_PATTERNS):
        raise ValueError('Sensitive or invalid text')
    return value


def safe_path(value):
    if not isinstance(value,str) or not 1<=len(value)<=180 or not re.fullmatch(r'[A-Za-z0-9_./-]+',value):
        raise ValueError('Invalid coding path')
    path=PurePosixPath(value)
    if path.is_absolute() or any(part in ('','.','..') or part.startswith('.') or part.endswith('.') or part.lower().split('.')[0] in ('con','prn','aux','nul',*(f'com{i}' for i in range(1,10)),*(f'lpt{i}' for i in range(1,10))) for part in value.split('/')):
        raise ValueError('Unsafe coding path')
    lowered=value.lower()
    if lowered.startswith(DENY_PREFIXES) or path.name.lower() in DENY_NAMES or lowered in {
        'docs/master_tasks.md', 'aibotmanh/issue_bridge.py',
    }:
        raise ValueError('Protected coding path')
    if value not in ('index.html','README.md') and not lowered.startswith(('aibotmanh/','web/','tests/test_','docs/')):
        raise ValueError('Path outside coding scope')
    if path.suffix.lower() not in ('.py','.js','.css','.html','.md'):
        raise ValueError('Unsupported coding file type')
    return value


def request_data(value):
    if not isinstance(value,dict) or set(value)!={'request_id','base_sha','instruction','paths'}:
        raise ValueError('Invalid coding request')
    if not re.fullmatch('[a-f0-9]{32}',value['request_id']) or not re.fullmatch('[a-f0-9]{40}',value['base_sha']):
        raise ValueError('Invalid request identity')
    safe_text(value['instruction'])
    if not 1<=len(value['instruction'].strip())<=5000 or not isinstance(value['paths'],list) or not 1<=len(value['paths'])<=8:
        raise ValueError('Invalid coding scope')
    paths=[safe_path(path) for path in value['paths']]
    if len({path.casefold() for path in paths})!=len(paths):raise ValueError('Duplicate coding path')
    return value


def validate_base_paths(paths,base_paths):
    canonical={}
    for path in base_paths:
        parts=path.split('/')
        for count in range(1,len(parts)+1):
            prefix='/'.join(parts[:count]);folded=prefix.casefold()
            if folded in canonical and canonical[folded]!=prefix:raise ValueError('Base tree has case aliases')
            canonical[folded]=prefix
    for path in paths:
        safe_path(path)
        parts=path.split('/')
        for count in range(1,len(parts)+1):
            prefix='/'.join(parts[:count])
            if canonical.get(prefix.casefold(),prefix)!=prefix:raise ValueError('Windows/Git path alias rejected')
            canonical[prefix.casefold()]=prefix


def result_data(raw,request,read_base,base_paths=()):
    request_data(request)
    validate_base_paths(request['paths'],base_paths)
    if not isinstance(raw,str) or len(raw.encode())>MAX_RESULT_BYTES:raise ValueError('Coding result exceeds limit')
    result=json.loads(raw)
    if not isinstance(result,dict) or set(result)!={'summary','changes'} or not isinstance(result['changes'],list) or len(result['changes'])>8:
        raise ValueError('Invalid coding result')
    safe_text(result['summary'])
    if len(result['summary'])>1000:raise ValueError('Summary exceeds limit')
    seen=set();resolved=[]
    for change in result['changes']:
        if not isinstance(change,dict) or set(change) not in ({'path','before_sha256','content'},{'path','before_sha256','content','edits'}):raise ValueError('Invalid change')
        path=safe_path(change['path'])
        if path not in request['paths'] or path.casefold() in seen:raise ValueError('Change outside exact allowed scope')
        seen.add(path.casefold())
        before=read_base(path)
        digest=hashlib.sha256(before).hexdigest() if before is not None else None
        if change['before_sha256']!=digest:raise ValueError('Stale file hash')
        edits=change.get('edits',[])
        if not isinstance(edits,list) or len(edits)>20:raise ValueError('Invalid edits')
        if edits:
            if before is None or change['content'] is not None:raise ValueError('Text edits require existing file and null content')
            content=before.decode('utf-8')
            for edit in edits:
                if not isinstance(edit,dict) or set(edit)!={'old','new'}:raise ValueError('Invalid text edit')
                old=safe_text(edit['old']);new=safe_text(edit['new'])
                if not old or len(old.encode())+len(new.encode())>20000 or content.count(old)!=1:raise ValueError('Text edit anchor missing/ambiguous/oversized')
                content=content.replace(old,new,1)
        else:
            content=safe_text(change['content'])
            if len(content.encode())>20000:raise ValueError('Full file result too large; use exact text edits')
        safe_text(content)
        if '\0' in content or len(content.encode())>500000:raise ValueError('Invalid final content')
        resolved.append({'path':path,'before_sha256':digest,'content':content})
    result['changes']=resolved
    canonical=json.dumps({'request':request,'changes':resolved},sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    return result,hashlib.sha256(canonical).hexdigest()
