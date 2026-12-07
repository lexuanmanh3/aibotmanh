"""Reject recognizable secrets before they enter project context or model prompts."""

import os
import re

from fastapi import HTTPException

PATTERNS = [
    re.compile(r'\b(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]{25,}'),
    re.compile(r'\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}'),
    re.compile(r'\b(?:AIza[A-Za-z0-9_-]{35}|ya29\.[A-Za-z0-9_.-]{20,}|1//[A-Za-z0-9_-]{20,}|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{12,})'),
    re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    re.compile(r'\b[0-9]{6,16}:[A-Za-z0-9_-]{30,100}\b'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    re.compile(r'(?i)\b(?:password|api[_ -]?key|access[_ -]?token)\s*[:=]\s*[\"\x27]?[A-Za-z0-9_+/=-]{20,}'),
]

SECRET_NAMES = ('APP_TOKEN', 'LLM_API_KEY', 'OPENAI_API_KEY', 'CODING_GITHUB_TOKEN', 'CODEX_API_KEY',
                'AIBOTMANH_OPENAI_API_KEY', 'AIBOTMANH_GEMINI_API_KEY', 'AIBOTMANH_OAUTH_VAULT_KEY', 'AIBOTMANH_PROVIDER_VAULT_KEY',
                'AIBOTMANH_GOOGLE_CLIENT_SECRET', 'AIBOTMANH_BRIDGE_GITHUB_TOKEN', 'OPENCLAW_GATEWAY_TOKEN',
                'AIBOTMANH_VILAO_API_KEY', 'VILAO_API_KEY', 'AIBOTMANH_DATABASE_URL',
                'AIBOTMANH_POSTGRES_IMPORT_URL', 'AIBOTMANH_POSTGRES_TEST_URL',
                'AIBOTMANH_DEV_APP_TOKEN', 'AIBOTMANH_DEV_TELEGRAM_TOKEN', 'AIBOTMANH_MCP_TOKEN')


def reject_secrets(text, configured=None, *, additional=()):
    if '\x00' in text:
        raise HTTPException(422, 'Text cannot contain null characters')
    configured = [os.getenv(name, '') for name in SECRET_NAMES] if configured is None else configured
    if any(pattern.search(text) for pattern in PATTERNS) or any(len(value)>=16 and value in text for value in (*configured, *additional)):
        raise HTTPException(422, 'Sensitive credential pattern detected; remove secrets before saving or sending to a model')


def reject_context(value, *, additional=()):
    """Check raw text before JSON escaping can obscure a configured secret."""
    if isinstance(value, str):
        reject_secrets(value, additional=additional)
    elif isinstance(value, dict):
        for key, item in value.items():
            reject_context(key, additional=additional)
            reject_context(item, additional=additional)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_context(item, additional=additional)


def safe_url(value):
    from urllib.parse import urlsplit, parse_qsl
    if not value:
        return
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError()
        if any(key.lower() in ('token','key','api_key','access_token','password','secret') for key,_ in parse_qsl(parsed.query)):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, 'Source URL must be HTTP(S) without embedded credentials or secret query parameters') from None
