"""Official Google Desktop OAuth and OpenAI Sign in with ChatGPT protocol."""

import base64
import hashlib
import os
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from fastapi import HTTPException

from aibotmanh.oauth_http import json_response, request
from aibotmanh.providers import ConfigurationError, ProviderError
from aibotmanh.sensitive import SECRET_NAMES, reject_secrets

CHATGPT = 'chatgpt_oauth'
VERTEX = 'vertex_oauth'
OAUTH_MODES = {CHATGPT, VERTEX}
CALLBACK = '/api/ai-connections/oauth/callback'
ISSUER = 'https://auth.openai.com'
RESOURCE = 'https://api.openai.com/v1'
GOOGLE_SCOPE = 'https://www.googleapis.com/auth/cloud-platform'
CHATGPT_SCOPES = 'openid profile email offline_access resource.invoke chatgpt.tokens.use.direct'
TOKEN_ENDPOINTS = {CHATGPT: ISSUER + '/api/accounts/oauth/token', VERTEX: 'https://oauth2.googleapis.com/token'}
AUTHORIZE_ENDPOINTS = {CHATGPT: ISSUER + '/api/accounts/authorize', VERTEX: 'https://accounts.google.com/o/oauth2/v2/auth'}


def new_pkce():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode()
    return {'state': secrets.token_urlsafe(32), 'verifier': verifier, 'challenge': challenge, 'method': 'S256'}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def validate_origin(value):
    if not re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{0,4}', value) or not 1024 <= int(value.rsplit(':', 1)[1]) <= 65535:
        raise ConfigurationError('BLOCKED: configure AIBOTMANH_OAUTH_ORIGIN as the exact HTTP loopback URL')
    return value


def google_client():
    client_id = os.getenv('AIBOTMANH_GOOGLE_CLIENT_ID', '')
    secret = os.getenv('AIBOTMANH_GOOGLE_CLIENT_SECRET', '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,160}\.apps\.googleusercontent\.com', client_id):
        raise ConfigurationError('BLOCKED: register and configure a Google desktop OAuth client')
    if len(secret) > 512 or not all(33 <= ord(c) <= 126 for c in secret):
        raise ConfigurationError('BLOCKED: invalid Google OAuth client secret')
    try:
        reject_secrets(secret, configured=[os.getenv(name, '') for name in SECRET_NAMES
                                           if name != 'AIBOTMANH_GOOGLE_CLIENT_SECRET'])
    except HTTPException:
        raise ConfigurationError('BLOCKED: invalid Google OAuth client secret') from None
    return client_id, secret


def authorize_url(mode, pending, pkce):
    params = {
        'client_id': pending['client_id'], 'redirect_uri': pending['redirect_uri'],
        'response_type': 'code', 'state': pkce['state'], 'code_challenge': pkce['challenge'],
        'code_challenge_method': 'S256',
    }
    if mode == CHATGPT:
        params.update(scope=CHATGPT_SCOPES, resource=RESOURCE, nonce=pending['nonce'],
                      ext_agent_host_id=pending['host_id'])
        if pending['client_id'] == 'dynamic_agent_client':
            params['agent_name_hint'] = 'AIBotManh'
    else:
        params.update(scope=GOOGLE_SCOPE, access_type='offline', prompt='consent')
    return AUTHORIZE_ENDPOINTS[mode] + '?' + urlencode(params)


def _form(values):
    return urlencode(values).encode('ascii')


def _token_request(mode, client_id, fields):
    form = {'client_id': client_id, **fields}
    if mode == CHATGPT:
        form['resource'] = RESOURCE
    else:
        configured_id, secret = google_client()
        if configured_id != client_id:
            raise ConfigurationError('BLOCKED: Google OAuth client changed; reconnect')
        if secret:
            form['client_secret'] = secret
    return json_response(TOKEN_ENDPOINTS[mode], {'Content-Type': 'application/x-www-form-urlencoded'},
                         data=_form(form), limit=65536)


def _credential(data, name):
    value = data.get(name)
    if not isinstance(value, str) or not 1 <= len(value) <= 16384 or not all(33 <= ord(c) <= 126 for c in value):
        raise ConfigurationError('BLOCKED: OAuth provider response lacks a valid credential')
    local = os.getenv('APP_TOKEN', '')
    if len(local) >= 16 and local in value:
        raise ConfigurationError('BLOCKED: invalid OAuth credential')
    return value


def _token_set(mode, data, client_id, previous=None):
    if not isinstance(data.get('token_type'), str) or data['token_type'].lower() != 'bearer':
        raise ConfigurationError('BLOCKED: unexpected OAuth token type')
    lifetime = data.get('expires_in')
    if type(lifetime) is not int or not 1 <= lifetime <= 86400:
        raise ConfigurationError('BLOCKED: invalid OAuth token expiry')
    granted = data.get('scope', previous['scope'] if previous else '')
    if not isinstance(granted, str) or len(granted) > 2000:
        raise ConfigurationError('BLOCKED: invalid OAuth scopes')
    required = {'chatgpt.tokens.use.direct', 'resource.invoke', 'offline_access'} if mode == CHATGPT else {GOOGLE_SCOPE}
    if not required.issubset(granted.split()):
        raise ConfigurationError('BLOCKED: required OAuth consent was not granted')
    if mode == VERTEX and previous and 'refresh_token' not in data:
        refresh = previous['refresh_token']
    else:
        refresh = _credential(data, 'refresh_token')
    if mode == CHATGPT and previous and secrets.compare_digest(refresh, previous['refresh_token']):
        raise ConfigurationError('BLOCKED: ChatGPT refresh token did not rotate')
    now = time.time()
    earliest = data.get('earliest_refresh_at', 0)
    if type(earliest) is not int or not 0 <= earliest < 2**53:
        raise ConfigurationError('BLOCKED: invalid OAuth refresh time')
    return {'access_token': _credential(data, 'access_token'), 'refresh_token': refresh, 'scope': granted,
            'client_id': client_id, 'expires_at': now + lifetime, 'earliest_refresh_at': earliest}


def _verify_openai_identity(raw, client_id, nonce):
    try:
        import jwt
        header = jwt.get_unverified_header(raw)
        kid = header.get('kid')
        if header.get('alg') != 'RS256' or not isinstance(kid, str) or not 1 <= len(kid) <= 256 or header.get('crit'):
            raise ValueError()
        keys = json_response(ISSUER + '/.well-known/jwks.json', {}, limit=65536).get('keys')
        if not isinstance(keys, list):
            raise ValueError()
        matching = [key for key in keys if isinstance(key, dict) and key.get('kid') == kid
                    and key.get('kty') == 'RSA' and key.get('use', 'sig') == 'sig' and key.get('alg', 'RS256') == 'RS256']
        if len(matching) != 1:
            raise ValueError()
        public_key = jwt.PyJWK.from_dict(matching[0], algorithm='RS256').key
        if public_key.key_size < 2048:
            raise ValueError()
        claims = jwt.decode(raw, key=public_key, algorithms=['RS256'], issuer=ISSUER, audience=client_id,
                            options={'require': ['iss', 'sub', 'aud', 'exp', 'iat', 'nonce']})
        if (claims.get('azp', client_id) != client_id
                or isinstance(claims['aud'], list) and len(claims['aud']) > 1 and claims.get('azp') != client_id
                or not isinstance(claims['nonce'], str) or claims['nonce'] != nonce
                or not isinstance(claims['sub'], str) or not 1 <= len(claims['sub']) <= 512):
            raise ValueError()
        return claims['sub']
    except ImportError:
        raise ConfigurationError('BLOCKED: install the reviewed OAuth dependencies') from None
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
        raise ConfigurationError('BLOCKED: ChatGPT identity validation failed') from None


def exchange(mode, pending, code, returned_client_id):
    client_id = pending['client_id']
    if mode == CHATGPT and client_id == 'dynamic_agent_client':
        if not re.fullmatch(r'oaiapp_[A-Za-z0-9_-]{1,150}', returned_client_id):
            raise ConfigurationError('BLOCKED: OpenAI did not issue a client ID')
        client_id = returned_client_id
    elif returned_client_id and returned_client_id != client_id:
        raise ConfigurationError('BLOCKED: OAuth client binding does not match')
    data = _token_request(mode, client_id, {'grant_type': 'authorization_code', 'code': code,
                                           'redirect_uri': pending['redirect_uri'], 'code_verifier': pending['verifier']})
    tokens = _token_set(mode, data, client_id)
    if mode == CHATGPT:
        identity_token = _credential(data, 'id_token')
        subject = _verify_openai_identity(identity_token, client_id, pending['nonce'])
        if pending.get('subject') and pending['subject'] != subject:
            raise ConfigurationError('BLOCKED: OAuth account changed during reauthorization')
        tokens.update(subject=subject)
    return tokens


def refresh(mode, previous):
    data = _token_request(mode, previous['client_id'], {'grant_type': 'refresh_token', 'refresh_token': previous['refresh_token']})
    return {**previous, **_token_set(mode, data, previous['client_id'], previous)}


def revoke_chatgpt(tokens):
    discovery = json_response(ISSUER + '/.well-known/openid-configuration', {}, limit=65536)
    endpoint = discovery.get('revocation_endpoint')
    url = urlsplit(endpoint) if isinstance(endpoint, str) else None
    if (discovery.get('issuer') != ISSUER or url is None or url.scheme != 'https'
            or url.netloc != 'auth.openai.com' or not re.fullmatch(r'/api/accounts/[a-z/]+', url.path)
            or url.query or url.fragment):
        raise ConfigurationError('BLOCKED: OpenAI revocation endpoint is unsupported')
    with request(endpoint, {'Content-Type': 'application/x-www-form-urlencoded'},
                 data=_form({'token': tokens['refresh_token'], 'token_type_hint': 'refresh_token',
                             'client_id': tokens['client_id']})) as response:
        if response.status != 200:
            raise ProviderError('OAuth revocation not confirmed')
