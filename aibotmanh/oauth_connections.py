"""Project-scoped authorization, one-time callback, and serialized token refresh."""

import os
import secrets
import time
import uuid

from fastapi import HTTPException

from aibotmanh import oauth_protocol as protocol
from aibotmanh.oauth_vault import Vault
from aibotmanh.providers import ConfigurationError, ProviderError, SensitiveConfigurationError
from aibotmanh.sensitive import reject_context
from aibotmanh.storage import connect

ATTEMPT_TTL = 300


def cookie_name(state):
    return 'aibotmanh_oauth_' + protocol.digest(state)[:20]


def _owner_fingerprint():
    return protocol.digest(os.getenv('APP_TOKEN', ''))


def options(mode):
    origin = protocol.validate_origin(os.getenv('AIBOTMANH_OAUTH_ORIGIN', ''))
    if mode == protocol.CHATGPT and os.getenv('AIBOTMANH_CHATGPT_OAUTH_ENABLED') != '1':
        raise ConfigurationError('BLOCKED: owner has not enabled eligible local ChatGPT OAuth')
    if mode == protocol.VERTEX:
        protocol.google_client()
    return origin, Vault()


def read_tokens(db, project_id, mode, vault):
    row = db.execute('SELECT * FROM ai_oauth_tokens WHERE project_id=? AND mode=?', (project_id, mode)).fetchone()
    if row is None:
        return None, None
    tokens = vault.open(row['sealed'], vault.aad('tokens', project_id, mode, row['token_id']))
    if mode == protocol.VERTEX and tokens['client_id'] != protocol.google_client()[0]:
        raise ConfigurationError('BLOCKED: Google OAuth client changed; reconnect')
    return row, tokens


def start(path, project_id, selection, request_origin):
    mode = selection['mode']
    if mode not in protocol.OAUTH_MODES:
        raise ConfigurationError('BLOCKED: select an OAuth provider for this project')
    origin, vault = options(mode)
    if request_origin != origin:
        raise ConfigurationError('BLOCKED: open the exact configured loopback URL before starting OAuth')
    pkce = protocol.new_pkce()
    state_hash = protocol.digest(pkce['state'])
    browser = secrets.token_urlsafe(32)
    pending = {'redirect_uri': origin + protocol.CALLBACK, 'verifier': pkce['verifier'],
               'nonce': secrets.token_urlsafe(32), 'browser': protocol.digest(browser), 'owner': _owner_fingerprint()}
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not _current(db, project_id, mode, selection['revision']):
            raise ConfigurationError('BLOCKED: project provider changed; restart sign-in')
        if mode == protocol.CHATGPT:
            db.execute('INSERT INTO ai_oauth_host VALUES (1,?) ON CONFLICT DO NOTHING', ('urn:uuid:' + str(uuid.uuid4()),))
            pending['host_id'] = db.execute('SELECT host_id FROM ai_oauth_host WHERE id=1').fetchone()[0]
            _, tokens = read_tokens(db, project_id, mode, vault)
            pending['client_id'] = tokens['client_id'] if tokens else 'dynamic_agent_client'
            if tokens:
                pending['subject'] = tokens['subject']
        else:
            pending['client_id'] = protocol.google_client()[0]
        db.execute('DELETE FROM ai_oauth_attempts WHERE expires_at<=? OR project_id=?', (time.time(), project_id))
        db.execute('''INSERT INTO ai_oauth_attempts(project_id,mode,state_hash,selection_revision,expires_at,sealed)
            VALUES(?,?,?,?,?,?)''', (project_id, mode, state_hash, selection['revision'], time.time() + ATTEMPT_TTL,
                                   vault.seal(pending, vault.aad('attempt', project_id, mode, state_hash))))
    return protocol.authorize_url(mode, pending, pkce), cookie_name(pkce['state']), browser


def _current(db, project_id, mode, revision):
    return db.execute('SELECT 1 FROM ai_project_settings WHERE project_id=? AND mode=? AND revision=?',
                      (project_id, mode, revision)).fetchone()


def complete(path, state, browser, request_origin, *, code='', provider_error='', client_id=''):
    state_hash = protocol.digest(state)
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM ai_oauth_attempts WHERE state_hash=?', (state_hash,)).fetchone()
        if row is None or row['claimed'] or row['expires_at'] <= time.time():
            raise ConfigurationError('OAuth attempt expired or already used')
        project_id, mode, revision = row['project_id'], row['mode'], row['selection_revision']
        origin, vault = options(mode)
        if request_origin != origin:
            raise ConfigurationError('OAuth callback origin mismatch')
        pending = vault.open(row['sealed'], vault.aad('attempt', project_id, mode, state_hash))
        if (not _current(db, project_id, mode, revision) or pending['redirect_uri'] != origin + protocol.CALLBACK
                or not secrets.compare_digest(pending['browser'], protocol.digest(browser))
                or not secrets.compare_digest(pending['owner'], _owner_fingerprint())):
            raise ConfigurationError('OAuth callback binding mismatch')
        db.execute('UPDATE ai_oauth_attempts SET claimed=1 WHERE state_hash=?', (state_hash,))
    try:
        if provider_error:
            return False
        if not 1 <= len(code) <= 4096 or not code.isascii() or not all(33 <= ord(c) <= 126 for c in code):
            raise ConfigurationError('Invalid OAuth authorization code')
        tokens = protocol.exchange(mode, pending, code, client_id)
        with connect(path) as db:
            db.execute('BEGIN IMMEDIATE')
            if (not _current(db, project_id, mode, revision) or not db.execute(
                    'SELECT 1 FROM ai_oauth_attempts WHERE state_hash=? AND claimed=1 AND expires_at>?',
                    (state_hash, time.time())).fetchone() or not secrets.compare_digest(pending['owner'], _owner_fingerprint())):
                raise ConfigurationError('OAuth authorization was replaced or expired')
            token_id = secrets.token_hex(16)
            db.execute('''INSERT INTO ai_oauth_tokens(project_id,mode,token_id,sealed) VALUES(?,?,?,?)
                ON CONFLICT(project_id) DO UPDATE SET mode=excluded.mode,token_id=excluded.token_id,
                sealed=excluded.sealed,refresh_claim=NULL''', (project_id, mode, token_id,
                    vault.seal(tokens, vault.aad('tokens', project_id, mode, token_id))))
            db.execute('UPDATE ai_project_settings SET revision=revision+1 WHERE project_id=?', (project_id,))
        return True
    finally:
        with connect(path) as db:
            db.execute('DELETE FROM ai_oauth_attempts WHERE state_hash=?', (state_hash,))


def credentials(path, project_id, selection, *, refresh=False, inspect=False):
    mode, revision = selection['mode'], selection['revision']
    _, vault = options(mode)
    with connect(path) as db:
        if not _current(db, project_id, mode, revision):
            raise ConfigurationError('BLOCKED: project provider changed')
        row, tokens = read_tokens(db, project_id, mode, vault)
    if row is None:
        raise ConfigurationError('BLOCKED: project OAuth authorization is required')
    try:
        reject_context((selection['model'], selection['cloud_project'], selection['location']),
                       additional=(tokens['access_token'], tokens['refresh_token']))
    except HTTPException:
        raise SensitiveConfigurationError('BLOCKED: sensitive project model configuration') from None
    now = time.time()
    if row['refresh_claim']:
        raise ConfigurationError('BLOCKED: OAuth renewal pending or interrupted; reconnect if it persists')
    if tokens['expires_at'] > now + 30 or tokens['expires_at'] > now and tokens['earliest_refresh_at'] > now:
        return row['token_id'], tokens, False
    if tokens['earliest_refresh_at'] > now:
        raise ConfigurationError('BLOCKED: OAuth access token expired or requires refresh')
    if refresh:
        token_id, renewed = _refresh(path, project_id, mode, revision, row['token_id'], vault)
        return token_id, renewed, False
    if inspect:
        return row['token_id'], tokens, True
    raise ConfigurationError('BLOCKED: OAuth access token expired or requires refresh')


def _refresh(path, project_id, mode, revision, token_id, vault):
    claim = secrets.token_hex(16)
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not _current(db, project_id, mode, revision):
            raise ConfigurationError('BLOCKED: project provider changed before refresh')
        row, previous = read_tokens(db, project_id, mode, vault)
        if row is None or row['refresh_claim'] or row['token_id'] != token_id:
            raise ConfigurationError('BLOCKED: OAuth credentials changed before refresh')
        db.execute('UPDATE ai_oauth_tokens SET refresh_claim=? WHERE project_id=?', (claim, project_id))
    # A lost response may have rotated the upstream token. Keep the claim on failure
    # or crash so neither another worker nor a restart can replay that refresh token.
    try:
        tokens = protocol.refresh(mode, previous)
    except (ProviderError, ConfigurationError):
        raise ConfigurationError('BLOCKED: OAuth refresh not confirmed; reconnect from the dashboard') from None
    next_id = secrets.token_hex(16)
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not _current(db, project_id, mode, revision):
            raise ConfigurationError('BLOCKED: project provider changed during refresh')
        changed = db.execute('''UPDATE ai_oauth_tokens SET token_id=?,sealed=?,refresh_claim=NULL
            WHERE project_id=? AND mode=? AND token_id=? AND refresh_claim=?''',
            (next_id, vault.seal(tokens, vault.aad('tokens', project_id, mode, next_id)), project_id, mode, token_id, claim))
        if changed.rowcount != 1:
            raise ConfigurationError('BLOCKED: OAuth credentials changed during refresh')
    return next_id, tokens
