"""Owner-managed project provider routing. No implicit provider fallback."""

from dataclasses import replace
import ipaddress
import os
import re
from typing import Annotated, Literal
from urllib.parse import parse_qs, quote, urlsplit

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import Field, SecretStr

from aibotmanh.auth import Principal, authenticate, authorize, owner_only, token_hash
from aibotmanh import oauth_connections as oauth
from aibotmanh.oauth_http import json_response
from aibotmanh.oauth_protocol import CALLBACK, CHATGPT, OAUTH_MODES, VERTEX, new_pkce as new_pkce, revoke_chatgpt
from aibotmanh.oauth_vault import Vault
from aibotmanh.providers import (ConfigurationError, ModelSettings, ProviderError, SAFE_PROVIDER_ERRORS,
                                SensitiveConfigurationError, VILAO_BASE_URL, VILAO_CHAT_KEY, read_limits)
from aibotmanh.schemas import Input
from aibotmanh.sensitive import reject_context
from aibotmanh.storage import connect

router = APIRouter(prefix='/api/ai-connections')
Identity = Annotated[Principal, Depends(authenticate)]
ProjectId = Annotated[int, Query(gt=0, le=2**63-1)]
Modes = Literal['legacy', 'openai_key', 'gemini_key', 'vilao_key', 'chatgpt_oauth', 'vertex_oauth', 'disabled']
KEYS = {'openai_key': 'AIBOTMANH_OPENAI_API_KEY', 'gemini_key': 'AIBOTMANH_GEMINI_API_KEY',
        'vilao_key': VILAO_CHAT_KEY}
MODEL = r'[A-Za-z0-9][A-Za-z0-9._:-]{0,119}'
VERTEX_MODEL = r'[A-Za-z0-9][A-Za-z0-9._-]{0,119}'
CLOUD_PROJECT = r'(?:[a-z][a-z0-9-]{4,28}[a-z0-9]|[1-9][0-9]{5,19})'
LOCATION = r'(?:global|[a-z]{2,20}(?:-[a-z]{2,20}){1,3}[0-9])'
CHATGPT_BUDGET_BLOCK = ('BLOCKED: ChatGPT plan inference does not accept an enforceable output-token cap; '
                        'the project budget boundary cannot authorize this request')


class ProviderKeyInput(Input):
    api_key: SecretStr | None = Field(default=None, min_length=16, max_length=512, repr=False)


class Selection(ProviderKeyInput):
    mode: Modes
    model: str = Field(default='', max_length=120)
    cloud_project: str = Field(default='', max_length=64)
    location: str = Field(default='', max_length=64)


class ModelCatalogRequest(ProviderKeyInput):
    mode: Literal['openai_key', 'gemini_key', 'vilao_key']


class InferenceCheck(Input):
    revision: int = Field(ge=0, le=2**63-1)


def read_selection(path, project_id):
    with connect(path) as db:
        db.execute('BEGIN')
        if not db.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
            raise HTTPException(404, 'Project not found')
        row = db.execute('SELECT * FROM ai_project_settings WHERE project_id=?', (project_id,)).fetchone()
        selected = dict(row) if row else {'mode': 'legacy', 'model': '', 'cloud_project': '', 'location': '', 'revision': 0}
        keys = {row['mode']: row['sealed'] for row in db.execute(
            'SELECT mode,sealed FROM ai_provider_keys WHERE project_id=?', (project_id,))}
        return {**selected, 'saved_key_modes': sorted(keys), 'sealed_key': keys.get(selected['mode'])}


def _validate_selection(mode, model, cloud_project, location):
    if mode in KEYS and not re.fullmatch(MODEL, model):
        raise ValueError('Invalid model identifier')
    if mode == CHATGPT and model and not re.fullmatch(MODEL, model):
        raise ValueError('Invalid ChatGPT model identifier')
    if mode in ('legacy', 'disabled') and model:
        raise ValueError('Model must be empty for this mode')
    if mode == VERTEX:
        if not (re.fullmatch(VERTEX_MODEL, model) and re.fullmatch(CLOUD_PROJECT, cloud_project)
                and re.fullmatch(LOCATION, location)):
            raise ValueError('Vertex requires a valid model, Google Cloud project and location')
    elif cloud_project or location:
        raise ValueError('Cloud project and location are only valid for Vertex')
    reject_context((model, cloud_project, location))


def _key_settings(mode, model, key):
    if not key or key != key.strip():
        raise ConfigurationError('BLOCKED: provider API key is not configured')
    env = dict(os.environ)
    if mode == 'vilao_key':
        env.update(LLM_PROVIDER='vilao', LLM_MODEL=model, **{VILAO_CHAT_KEY: key})
        return ModelSettings.from_env(env)
    env.update(LLM_PROVIDER='openai' if mode == 'openai_key' else 'openai-compatible', LLM_API_KEY=key, LLM_MODEL=model)
    if mode == 'gemini_key':
        env['LLM_BASE_URL'] = 'https://generativelanguage.googleapis.com/v1beta/openai'
    return replace(ModelSettings.from_env(env), provider='gemini' if mode == 'gemini_key' else 'openai')


def _read_provider_key(vault, project_id, mode, sealed):
    key = vault.open(sealed, vault.aad('provider-key', project_id, mode, 'key')).get('key')
    if not isinstance(key, str) or not re.fullmatch(r'[!-~]{16,512}', key):
        raise ConfigurationError('BLOCKED: invalid saved provider API key')
    return key


def _validate_entered_key(secret):
    key = secret.get_secret_value()
    if not re.fullmatch(r'[!-~]{16,512}', key):
        raise HTTPException(422, 'Định dạng API key không hợp lệ.')
    return key


def _reject_workspace_key(db, key):
    if db.execute('SELECT 1 FROM project_credentials WHERE token_hash=?', (token_hash(key),)).fetchone():
        raise HTTPException(422, 'AIBotManh project token cannot be used as a provider API key')


def save_selection(path, project_id, selection, *, disconnect=False, remove_dashboard_keys=False):
    try:
        _validate_selection(selection.mode, selection.model, selection.cloud_project, selection.location)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    sealed = None
    if selection.api_key is not None:
        if selection.mode not in KEYS:
            raise HTTPException(422, 'Choose an API key connection method')
        key = _validate_entered_key(selection.api_key)
        try:
            _key_settings(selection.mode, selection.model, key)
        except ConfigurationError as error:
            raise HTTPException(422, str(error)) from None
        try:
            vault = Vault(provider_keys=True)
        except ConfigurationError as error:
            raise HTTPException(503, str(error)) from None
        sealed = vault.seal({'key': key}, vault.aad('provider-key', project_id, selection.mode, 'key'))
    tokens, revoke_status = None, None
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
            raise HTTPException(404, 'Project not found')
        previous = db.execute('SELECT mode FROM ai_project_settings WHERE project_id=?', (project_id,)).fetchone()
        if previous is not None and previous['mode'] != selection.mode:
            if disconnect and previous['mode'] == CHATGPT:
                try:
                    row, tokens = oauth.read_tokens(db, project_id, CHATGPT, Vault())
                    if row and row['refresh_claim']:
                        # The saved token may no longer be the current renewable session.
                        tokens, revoke_status = None, 'not_confirmed'
                except ConfigurationError:
                    revoke_status = 'not_confirmed'
            elif disconnect and previous['mode'] == VERTEX:
                revoke_status = 'local_only'
            db.execute('DELETE FROM ai_oauth_tokens WHERE project_id=?', (project_id,))
        db.execute('DELETE FROM ai_oauth_attempts WHERE project_id=?', (project_id,))
        if remove_dashboard_keys:
            db.execute('DELETE FROM ai_provider_keys WHERE project_id=?', (project_id,))
        if sealed is not None:
            _reject_workspace_key(db, key)
            db.execute('''INSERT INTO ai_provider_keys(project_id,mode,sealed) VALUES(?,?,?)
                          ON CONFLICT(project_id,mode) DO UPDATE SET sealed=excluded.sealed''',
                       (project_id, selection.mode, sealed))
        elif selection.model:
            row = db.execute('SELECT sealed FROM ai_provider_keys WHERE project_id=? AND mode=?',
                             (project_id, selection.mode)).fetchone()
            if row:
                try:
                    stored_key = _read_provider_key(Vault(provider_keys=True), project_id, selection.mode, row['sealed'])
                except ConfigurationError as error:
                    raise HTTPException(503, str(error)) from None
                reject_context(selection.model, additional=(stored_key,))
        db.execute('''INSERT INTO ai_project_settings(project_id,mode,model,revision,cloud_project,location)
            VALUES(?,?,?,1,?,?) ON CONFLICT(project_id) DO UPDATE SET mode=excluded.mode,model=excluded.model,
            revision=ai_project_settings.revision+1,cloud_project=excluded.cloud_project,location=excluded.location''',
            (project_id, selection.mode, selection.model, selection.cloud_project, selection.location))
    if tokens:
        try:
            revoke_chatgpt(tokens)
            revoke_status = 'revoked'
        except (ConfigurationError, ProviderError):
            revoke_status = 'not_confirmed'
    return revoke_status


def _resolve(path, project_id, selection, *, inference, refresh):
    mode, model = selection['mode'], selection['model']
    revision = selection['revision']
    if mode == 'legacy':
        return replace(ModelSettings.from_env(), route_revision=revision)
    if mode == 'disabled':
        raise ConfigurationError('AI disconnected for this project')
    try:
        _validate_selection(mode, model, selection['cloud_project'], selection['location'])
    except HTTPException:
        raise SensitiveConfigurationError('BLOCKED: sensitive project model configuration') from None
    except ValueError:
        raise ConfigurationError('BLOCKED: invalid project model configuration') from None
    if mode in KEYS:
        sealed = selection['sealed_key']
        key = (os.getenv(KEYS[mode], '') if sealed is None
               else _read_provider_key(Vault(provider_keys=True), project_id, mode, sealed))
        return replace(_key_settings(mode, model, key), route_revision=revision)
    if mode not in OAUTH_MODES:
        raise ConfigurationError('BLOCKED: unknown project provider')
    token_id, tokens, refresh_required = oauth.credentials(
        path, project_id, selection, refresh=refresh and (mode != CHATGPT or not inference),
        inspect=not inference and not refresh or mode == CHATGPT and inference)
    if mode == CHATGPT and inference:
        raise ConfigurationError(CHATGPT_BUDGET_BLOCK)
    timeout, maximum = read_limits(os.environ)
    if mode == CHATGPT:
        base_url, provider = 'https://api.openai.com/v1', 'chatgpt'
    else:
        location = selection['location']
        host = 'aiplatform.googleapis.com' if location == 'global' else f'{location}-aiplatform.googleapis.com'
        base_url, provider = f"https://{host}/v1/projects/{selection['cloud_project']}/locations/{location}", 'vertex'
    try:
        reject_context((model, selection['location'], selection['cloud_project']), additional=(tokens['access_token'], tokens['refresh_token']))
    except HTTPException:
        raise SensitiveConfigurationError('BLOCKED: sensitive project model configuration') from None
    return ModelSettings(provider, base_url, model, tokens['access_token'], timeout, maximum, route_revision=revision,
                         route_token_id=token_id, extra_credentials=(tokens['refresh_token'],),
                         oauth_refresh_required=refresh_required)


def resolve_settings(path, project_id):
    return _resolve(path, project_id, read_selection(path, project_id), inference=True, refresh=True)


def assert_route_current(db, project_id, settings):
    row = db.execute('SELECT revision FROM ai_project_settings WHERE project_id=?', (project_id,)).fetchone()
    if (row['revision'] if row else 0) != settings.route_revision:
        raise HTTPException(409, 'Project provider changed before dispatch')
    if settings.route_token_id is not None and not db.execute('''SELECT 1 FROM ai_oauth_tokens
        WHERE project_id=? AND token_id=? AND refresh_claim IS NULL''', (project_id, settings.route_token_id)).fetchone():
        raise HTTPException(409, 'Project OAuth credentials changed before dispatch')


def status(path, project_id):
    selected = read_selection(path, project_id)
    mode = selected['mode']
    public = {key: selected[key] for key in ('mode', 'model', 'cloud_project', 'location', 'revision')}
    public['saved_key_modes'] = selected['saved_key_modes']
    try:
        Vault(provider_keys=True)
    except ConfigurationError:
        public['dashboard_key_available'] = False
    else:
        public['dashboard_key_available'] = True
    try:
        reject_context(public)
    except HTTPException:
        public.update(model='', cloud_project='', location='')
    try:
        settings = _resolve(path, project_id, selected, inference=False, refresh=False)
    except ConfigurationError as error:
        if isinstance(error, SensitiveConfigurationError):
            public.update(model='', cloud_project='', location='')
        return {**public, 'configured': False, 'status': 'disconnected' if mode == 'disabled' else 'blocked', 'reason': str(error)}
    if mode == CHATGPT:
        return {**public, 'configured': False, 'status': 'authorized_inference_blocked', 'reason': CHATGPT_BUDGET_BLOCK,
                'provider': 'chatgpt', 'resolved_model': settings.model}
    readiness = 'refresh_required' if settings.oauth_refresh_required else (
        'authorized_unverified' if mode == VERTEX else 'configured_unverified')
    return {**public, 'configured': True, 'status': readiness,
            'provider': settings.provider, 'resolved_model': settings.model}


def probe(settings):
    """Check bounded metadata at the configured official provider only."""
    provider, model = settings.provider, settings.model
    headers = {'Authorization': 'Bearer ' + settings.api_key}
    if provider == 'openai' and settings.base_url == 'https://api.openai.com/v1':
        url = settings.base_url + '/models/' + quote(model, safe='')
    elif provider == 'gemini':
        url = 'https://generativelanguage.googleapis.com/v1beta/models/' + quote(model, safe='')
        headers = {'x-goog-api-key': settings.api_key}
    elif provider == 'vilao' and settings.base_url == VILAO_BASE_URL:
        url = VILAO_BASE_URL + '/models'
    elif provider == 'chatgpt':
        url = 'https://api.openai.com/v1/models'
    elif provider == 'vertex':
        return {'status': 'blocked', 'reason': 'Vertex IAM/model access requires an authorized inference test'}
    else:
        return {'status': 'blocked', 'reason': 'Metadata check is not supported for this provider'}
    try:
        body = json_response(url, headers, limit=262144)
    except ProviderError as error:
        return {'status': 'error', 'reason': SAFE_PROVIDER_ERRORS.get(error.code, 'Provider metadata check failed')}
    if provider == 'openai':
        accepted = body.get('id') == model and body.get('object') == 'model'
    elif provider == 'gemini':
        methods = body.get('supportedGenerationMethods')
        accepted = body.get('name') == 'models/' + model and isinstance(methods, list) and 'generateContent' in methods
    elif provider == 'vilao':
        models = body.get('data')
        accepted = isinstance(models, list) and any(isinstance(info, dict) and info.get('id') == model for info in models)
    else:
        models = body.get('models')
        accepted = isinstance(models, list) and any(isinstance(info, dict) and info.get('slug') == model
                                                    and info.get('visibility') == 'list' for info in models)
    if not accepted:
        return {'status': 'error', 'reason': 'Provider response did not verify this model'}
    return {'status': 'metadata_verified', 'reason': 'Model metadata accessible; inference unverified'}


def _owner(principal, project_id):
    authorize(principal, project_id, write=True)
    owner_only(principal)


def _require_key_transport(request, api_key):
    if api_key is not None and request.url.scheme != 'https':
        try:
            local = (request.app.state.settings.run_mode == 'local-test'
                     and request.url.hostname in ('localhost', '127.0.0.1', '::1') and request.client is not None
                     and ipaddress.ip_address(request.client.host).is_loopback)
        except ValueError:
            local = False
        if not local:
            raise HTTPException(403, 'Use HTTPS or the local loopback dashboard to save an API key')


@router.get('')
def get_connection(request: Request, project_id: ProjectId, principal: Identity):
    authorize(principal, project_id)
    return status(request.app.state.db_path, project_id)


@router.put('')
def put_connection(request: Request, project_id: ProjectId, principal: Identity, selection: Selection):
    _owner(principal, project_id)
    _require_key_transport(request, selection.api_key)
    path = request.app.state.db_path
    revoke_status = save_selection(path, project_id, selection, disconnect=selection.mode == 'disabled')
    return {**status(path, project_id), 'upstream_revocation': revoke_status}


@router.delete('')
def disconnect_connection(request: Request, project_id: ProjectId, principal: Identity):
    _owner(principal, project_id)
    path = request.app.state.db_path
    revoke_status = save_selection(path, project_id, Selection(mode='disabled'), disconnect=True, remove_dashboard_keys=True)
    return {**status(path, project_id), 'upstream_revocation': revoke_status}


@router.post('/check')
def check_connection(request: Request, project_id: ProjectId, principal: Identity):
    _owner(principal, project_id)
    path = request.app.state.db_path
    selected = read_selection(path, project_id)
    try:
        settings = _resolve(path, project_id, selected, inference=False, refresh=True)
    except ConfigurationError as error:
        return {'status': 'blocked', 'reason': str(error)}
    return probe(settings)


@router.post('/models')
def list_models(request: Request, project_id: ProjectId, principal: Identity, value: ModelCatalogRequest):
    _owner(principal, project_id)
    _require_key_transport(request, value.api_key)
    path, mode = request.app.state.db_path, value.mode
    with connect(path) as db:
        if not db.execute('SELECT 1 FROM projects WHERE id=?', (project_id,)).fetchone():
            raise HTTPException(404, 'Project not found')
        if value.api_key is not None:
            key = _validate_entered_key(value.api_key)
            _reject_workspace_key(db, key)
            stored = None
        else:
            key = os.getenv(KEYS[mode], '')
            stored = db.execute('SELECT sealed FROM ai_provider_keys WHERE project_id=? AND mode=?',
                                (project_id, mode)).fetchone()
    try:
        if stored:
            key = _read_provider_key(Vault(provider_keys=True), project_id, mode, stored['sealed'])
        settings = _key_settings(mode, 'catalog-placeholder', key)
    except ConfigurationError as error:
        raise HTTPException(422 if value.api_key is not None else 503, str(error)) from None

    google = mode == 'gemini_key'
    url = ('https://generativelanguage.googleapis.com/v1beta/models?pageSize=100'
           if google else settings.base_url + '/models')
    headers = {'x-goog-api-key': key} if google else {'Authorization': 'Bearer ' + key}
    try:
        body = json_response(url, headers, limit=524288)
    except ProviderError as error:
        raise HTTPException(502, SAFE_PROVIDER_ERRORS.get(error.code, 'Không đọc được danh sách model.')) from None
    items = body.get('models' if google else 'data')
    if not isinstance(items, list):
        raise HTTPException(502, 'Danh sách model từ provider có định dạng không hợp lệ.')
    ids = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        model = item.get('name' if google else 'id')
        if google:
            methods = item.get('supportedGenerationMethods')
            if not isinstance(methods, list) or 'generateContent' not in methods or not isinstance(model, str):
                continue
            model = model.removeprefix('models/')
        if not isinstance(model, str) or not re.fullmatch(MODEL, model):
            continue
        try:
            reject_context(model, additional=(key,))
        except HTTPException:
            continue
        ids.add(model)
    return {'models': sorted(ids)[:300], 'partial': len(ids) > 300 or bool(google and body.get('nextPageToken'))}


@router.post('/test')
def test_connection(request: Request, project_id: ProjectId, principal: Identity, value: InferenceCheck,
                    idempotency_key: str | None = Header(default=None)):
    _owner(principal, project_id)
    from aibotmanh.chat import ChatService
    return ChatService(request.app.state.db_path).test_model(project_id, value.revision, idempotency_key)


def _origin(request):
    parts = urlsplit(str(request.base_url))
    return f'{parts.scheme}://{parts.netloc}'


@router.post('/oauth/start')
def start_oauth(request: Request, response: Response, project_id: ProjectId, principal: Identity):
    _owner(principal, project_id)
    path = request.app.state.db_path
    selected = read_selection(path, project_id)
    try:
        _validate_selection(selected['mode'], selected['model'], selected['cloud_project'], selected['location'])
        url, name, cookie = oauth.start(path, project_id, selected, _origin(request))
    except (ConfigurationError, ValueError) as error:
        raise HTTPException(503, str(error)) from None
    response.set_cookie(name, cookie, max_age=oauth.ATTEMPT_TTL, httponly=True, samesite='lax', path=CALLBACK)
    return {'authorize_url': url}


class OAuthCallbackLogGuard:
    """Remove callback query data from the ASGI scope used by Uvicorn access logs."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope['path'].rstrip('/') == CALLBACK:
            query = scope.get('query_string', b'')
            scope['query_string'] = b''
            scope.setdefault('state', {})['oauth_query'] = query if len(query) <= 12288 else b''
        await self.app(scope, receive, send)


@router.get('/oauth/callback', include_in_schema=False)
def oauth_callback(request: Request):
    name = ''
    try:
        parsed = parse_qs(request.state.oauth_query.decode('ascii'), max_num_fields=12, keep_blank_values=True)
        if any(len(values) != 1 for values in parsed.values()):
            raise ValueError()
        fields = {key: values[0] for key, values in parsed.items()}
        state = fields.get('state', '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', state):
            raise ValueError()
        name = oauth.cookie_name(state)
        oauth.complete(request.app.state.db_path, state, request.cookies.get(name, ''), _origin(request),
                       code=fields.get('code', ''), provider_error=fields.get('error', ''),
                       client_id=fields.get('client_id', ''))
    except (ValueError, ProviderError):
        pass
    response = RedirectResponse('/api/ai-connections/oauth/done', status_code=303, headers={'Referrer-Policy': 'no-referrer'})
    if name:
        response.delete_cookie(name, path=CALLBACK, httponly=True, samesite='lax')
    return response


@router.get('/oauth/done', include_in_schema=False)
def oauth_done():
    return HTMLResponse('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Cấu hình AI</title>'
                        '<p>Quay lại tab AIBotManh và xem kết quả ở mục Cấu hình AI.</p></html>',
                        headers={'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'"})
