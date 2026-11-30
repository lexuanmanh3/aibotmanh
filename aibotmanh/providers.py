"""Provider boundary. No tool execution, implicit fallback, or automatic retry."""

from dataclasses import dataclass, field
import ipaddress
import json
import os
from typing import Protocol
from urllib.parse import unquote, urlsplit
import urllib.error
import urllib.request


class ConfigurationError(ValueError):
    pass


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelSettings:
    provider: str
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: int = 60
    max_tokens: int = 2000

    @classmethod
    def from_env(cls, environ=None):
        environ=os.environ if environ is None else environ
        provider = environ.get("LLM_PROVIDER", "openai").strip()
        if provider not in {"openai", "openai-compatible"}:
            raise ConfigurationError("Unsupported LLM_PROVIDER")
        if provider == "openai":
            base_url = "https://api.openai.com/v1"
            key = environ.get("LLM_API_KEY") or environ.get("OPENAI_API_KEY", "")
            model = environ.get("LLM_MODEL") or environ.get("OPENAI_MODEL", "")
        else:
            base_url = environ.get("LLM_BASE_URL", "")
            key = environ.get("LLM_API_KEY", "")
            model = environ.get("LLM_MODEL", "")
        try:
            parsed = urlsplit(base_url)
            parsed.port  # Also rejects malformed/non-numeric ports.
            is_loopback = parsed.hostname == "localhost"
            try:
                is_loopback = is_loopback or ipaddress.ip_address(parsed.hostname or "").is_loopback
            except ValueError:
                pass
            if (not parsed.hostname or parsed.username is not None or parsed.password is not None
                    or parsed.query or parsed.fragment
                    or (parsed.scheme != "https" and not (parsed.scheme == "http" and is_loopback))):
                raise ValueError()
        except ValueError as error:
            raise ConfigurationError("LLM_BASE_URL must be HTTPS, or HTTP on literal loopback/localhost; no credentials/query/fragment") from error
        if not model.strip():
            raise ConfigurationError("Configure LLM_MODEL (or OPENAI_MODEL for openai)")
        if len(model)>200 or len(base_url)>2000 or any(ord(c)<32 or ord(c)==127 for c in model+base_url+key):
            raise ConfigurationError('Invalid model configuration text')
        from fastapi import HTTPException
        from aibotmanh.sensitive import reject_secrets
        try:
            reject_secrets(model+'\n'+unquote(base_url),configured=[environ.get(name,'') for name in ('APP_TOKEN','LLM_API_KEY','OPENAI_API_KEY')])
        except HTTPException:
            raise ConfigurationError('Sensitive credential detected in model identifier or endpoint') from None
        owner=environ.get('APP_TOKEN','')
        if len(owner)>=16 and owner in key:
            raise ConfigurationError('Workspace owner token cannot be used as a provider credential')
        if not key and not is_loopback:
            raise ConfigurationError("Configure model API key for remote provider")
        try:
            timeout = int(environ.get("LLM_TIMEOUT_SECONDS", "60"))
            max_tokens = int(environ.get("LLM_MAX_TOKENS", "2000"))
            if not 1 <= timeout <= 120 or not 1 <= max_tokens <= 16000:
                raise ValueError()
        except ValueError as error:
            raise ConfigurationError("Invalid model timeout or token limit") from error
        return cls(provider, base_url.rstrip("/"), model.strip(), key, timeout, max_tokens)


class DraftProvider(Protocol):
    def generate(self, messages: list[dict[str, str]]) -> str: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward API credentials through redirects.


class ChatCompletionsProvider:
    def __init__(self, settings: ModelSettings):
        self.settings = settings
        self.last_usage = None

    def generate(self, messages: list[dict[str, str]]) -> str:
        settings = self.settings
        payload = {"model": settings.model, "messages": messages}
        payload["max_completion_tokens" if settings.provider == "openai" else "max_tokens"] = settings.max_tokens
        headers = {"Content-Type": "application/json"}
        if settings.api_key:
            headers["Authorization"] = "Bearer " + settings.api_key
        request = urllib.request.Request(settings.base_url + "/chat/completions",
                                         data=json.dumps(payload).encode(), headers=headers)
        # Do not silently send private data through inherited proxy settings.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open(request, timeout=settings.timeout) as response:
                raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Response exceeds limit")
            body = json.loads(raw)
            self.last_usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
            result = body["choices"][0]["message"]["content"]
            if not isinstance(result, str) or not result.strip():
                raise ValueError("Empty or non-text model response")
            return result
        except urllib.error.HTTPError as error:
            error.close()
            raise ProviderError("Model request failed") from error
        except Exception as error:
            raise ProviderError("Model request failed") from error


def create_provider(settings: ModelSettings) -> DraftProvider:
    return ChatCompletionsProvider(settings)
