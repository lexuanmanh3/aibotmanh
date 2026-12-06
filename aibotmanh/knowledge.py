"""Scoped versioned text ingestion, owner verification and full-text retrieval."""

import hashlib
from pathlib import Path
import re
import secrets
import time
import unicodedata

from fastapi import HTTPException

from aibotmanh.policy import require_tool
from aibotmanh.sensitive import reject_secrets, safe_url
from aibotmanh.storage import connect, is_postgres
from aibotmanh.tasks import project_exists


def find_item(connection, item_id, project_id):
    row = connection.execute('SELECT * FROM knowledge_items WHERE id=? AND project_id=?', (item_id, project_id)).fetchone()
    if not row:
        raise HTTPException(404, 'Knowledge item not found in project')
    return row


def search_text(content):
    plain = unicodedata.normalize('NFKD', content.casefold().replace('đ', 'd'))
    words = ''.join(char for char in plain if not unicodedata.combining(char))
    return ' '.join(re.findall(r'[^\W_]+', words))


def index_version(connection, version_id, content):
    indexed = search_text(content) if is_postgres(connection) else content
    connection.execute('INSERT INTO knowledge_fts(version_id,content) VALUES(?,?)', (version_id, indexed))


def write_version(connection, item_id, project_id, value, actor_role):
    reject_secrets(value.content+'\n'+value.source_label+'\n'+value.source_url)
    safe_url(value.source_url)
    version_id = secrets.token_hex(16)
    version = connection.execute('SELECT COALESCE(max(version),0)+1 FROM knowledge_versions WHERE item_id=?', (item_id,)).fetchone()[0]
    digest = hashlib.sha256(value.content.encode()).hexdigest()
    connection.execute("INSERT INTO knowledge_versions(id,project_id,item_id,version,content,content_hash,source_label,source_url,source_status) VALUES(?,?,?,?,?,?,?,?,'provided_not_fetched')", (version_id,project_id,item_id,version,value.content,digest,value.source_label,value.source_url))
    index_version(connection, version_id, value.content)
    connection.execute("UPDATE knowledge_items SET current_version=?,status='candidate',confirmed_by=NULL,attestation=NULL WHERE id=? AND project_id=?", (version_id,item_id,project_id))
    connection.execute("INSERT INTO knowledge_events(project_id,item_id,version_id,event,actor_role) VALUES(?,?,?,'version_proposed',?)", (project_id,item_id,version_id,actor_role))
    return {'id':item_id,'version_id':version_id,'version':version,'status':'candidate','content_hash':digest,'source_status':'provided_not_fetched'}


def retrieve(connection, project_id, query, limit=10):
    require_tool(connection, project_id, 'knowledge.read')
    tokens = re.findall(r'\w+',query,flags=re.UNICODE)[:20]
    if not tokens:
        return []
    if is_postgres(connection):
        match = ' | '.join(search_text(' '.join(tokens)).split())
        if not match:
            return []
        join_query = "CROSS JOIN to_tsquery('simple', ?) AS search(query)"
        predicate, rank = 'f.document @@ search.query', 'ts_rank(f.document,search.query) DESC'
    else:
        match = ' OR '.join('"'+token.replace('"','""')+'"' for token in tokens)
        join_query = ''
        predicate, rank = 'knowledge_fts MATCH ?', 'bm25(knowledge_fts)'
    rows = connection.execute(f"""SELECT k.id,k.title,k.kind,k.status,k.expires_at,k.confirmed_by,k.attestation,
                      v.id version_id,v.version,v.content,v.content_hash,v.source_label,v.source_url,v.source_status,v.created_at
                      FROM knowledge_fts f JOIN knowledge_versions v ON v.id=f.version_id
                      JOIN knowledge_items k ON k.id=v.item_id AND k.project_id=v.project_id AND k.current_version=v.id
                      {join_query}
                      WHERE {predicate} AND k.project_id=? AND k.status='confirmed'
                      AND (k.expires_at IS NULL OR k.expires_at>?)
                      ORDER BY {rank},v.created_at DESC,v.id LIMIT ?""", (match,project_id,time.time(),limit)).fetchall()
    result=[]
    for row in rows:
        item=dict(row)
        content=item.pop('content')
        if hashlib.sha256(content.encode()).hexdigest()!=item['content_hash']:
            raise HTTPException(409,'Stored source snapshot integrity check failed')
        hit=re.search('|'.join(re.escape(token) for token in tokens),content,flags=re.IGNORECASE)
        start=max(0,(hit.start() if hit else 0)-300)
        end=min(len(content),start+2500)
        item.update(excerpt=content[start:end],excerpt_start=start,excerpt_end=end,verification='owner_attestation')
        result.append(item)
    return result


class KnowledgeService:
    def __init__(self,path:Path):
        self.path=path

    def create(self,project_id,value,actor_role):
        reject_secrets(value.title)
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            project_exists(connection,project_id)
            require_tool(connection,project_id,'knowledge.ingest')
            item_id=secrets.token_hex(16)
            connection.execute("INSERT INTO knowledge_items(id,project_id,title,kind,status,expires_at) VALUES(?,?,?,?,'candidate',?)", (item_id,project_id,value.title,value.kind,value.expires_at))
            return write_version(connection,item_id,project_id,value,actor_role)

    def revise(self,item_id,project_id,value,actor_role):
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            find_item(connection,item_id,project_id)
            require_tool(connection,project_id,'knowledge.ingest')
            return write_version(connection,item_id,project_id,value,actor_role)

    def review(self,item_id,project_id,value):
        reject_secrets(value.attestation)
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            item=find_item(connection,item_id,project_id)
            if item['current_version']!=value.version_id:
                raise HTTPException(409,'Knowledge version is stale')
            version=connection.execute('SELECT * FROM knowledge_versions WHERE id=? AND item_id=? AND project_id=?',(value.version_id,item_id,project_id)).fetchone()
            if not version or hashlib.sha256(version['content'].encode()).hexdigest()!=version['content_hash']:
                raise HTTPException(409,'Source snapshot integrity check failed')
            if item['status']!='candidate':
                raise HTTPException(409,'Knowledge is not awaiting verification')
            status='confirmed' if value.decision=='confirm' else 'rejected'
            connection.execute('UPDATE knowledge_items SET status=?,confirmed_by=?,attestation=? WHERE id=? AND project_id=?', (status,'owner',value.attestation,item_id,project_id))
            connection.execute('INSERT INTO knowledge_events(project_id,item_id,version_id,event,actor_role) VALUES(?,?,?,?,?)',(project_id,item_id,value.version_id,status,'owner'))
        return {'id':item_id,'version_id':value.version_id,'status':status,'verification':'owner_attestation','source_status':'provided_not_fetched'}

    def rollback(self,item_id,project_id,value):
        reject_secrets(value.attestation)
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            find_item(connection,item_id,project_id)
            version=connection.execute('SELECT * FROM knowledge_versions WHERE id=? AND item_id=? AND project_id=?',(value.version_id,item_id,project_id)).fetchone()
            if not version or hashlib.sha256(version['content'].encode()).hexdigest()!=version['content_hash']:
                raise HTTPException(404,'Valid historical version not found in project')
            connection.execute("UPDATE knowledge_items SET current_version=?,status='confirmed',confirmed_by='owner',attestation=? WHERE id=? AND project_id=?",(value.version_id,value.attestation,item_id,project_id))
            connection.execute("INSERT INTO knowledge_events(project_id,item_id,version_id,event,actor_role) VALUES(?,?,?,'rollback_confirmed','owner')",(project_id,item_id,value.version_id))
        return {'status':'confirmed','version_id':value.version_id,'verification':'owner_attestation'}

    def delete(self,item_id,project_id):
        with connect(self.path) as connection:
            connection.execute('BEGIN IMMEDIATE')
            find_item(connection,item_id,project_id)
            # Purge source content and FTS rows, not just a visibility flag. Existing
            # task drafts/backups may contain derived material and have separate retention.
            connection.execute('DELETE FROM knowledge_fts WHERE version_id IN (SELECT id FROM knowledge_versions WHERE item_id=? AND project_id=?)',(item_id,project_id))
            connection.execute('DELETE FROM knowledge_events WHERE item_id=? AND project_id=?',(item_id,project_id))
            connection.execute('DELETE FROM knowledge_versions WHERE item_id=? AND project_id=?',(item_id,project_id))
            connection.execute('DELETE FROM knowledge_items WHERE id=? AND project_id=?',(item_id,project_id))
        return {'status':'deleted','scope':'knowledge versions, snapshots, FTS and item events; derived drafts and backups are separate'}
