"""Provider boundary. No tool execution, implicit fallback, or automatic retry."""

from dataclasses import dataclass, field
import ipaddress
import json
import os
import re
from typing import Protocol
from urllib.parse import unquote, urlsplit
import urllib.error
import urllib.request


VILAO_BASE_URL = "https://api.vilao.ai/v1"
VILAO_CHAT_KEY = "AIBOTMANH_VILAO_API_KEY"


class ConfigurationError(ValueError):
    pass


class SensitiveConfigurationError(ConfigurationError):
    """Configuration metadata must be removed from status output."""


def read_limits(environ):
    try:
        timeout = int(environ.get('LLM_TIMEOUT_SECONDS', '60'))
        max_tokens = int(environ.get('LLM_MAX_TOKENS', '2000'))
        if not 1 <= timeout <= 120 or not 1 <= max_tokens <= 16000:
            raise ValueError()
    except ValueError:
        raise ConfigurationError('Invalid model timeout or token limit') from None
    return timeout, max_tokens


def normalized_usage(value):
    if not isinstance(value,dict):return None
    return {name:number for name in ('prompt_tokens','completion_tokens','total_tokens')
            if isinstance(number:=value.get(name),int) and not isinstance(number,bool) and 0<=number<=2**63-1}


SAFE_PROVIDER_ERRORS = {
    "http_400": "HTTP 400 — tham số hoặc model không được provider chấp nhận",
    "http_401": "HTTP 401 — API key sai hoặc không hợp lệ",
    "http_402": "HTTP 402 — tài khoản provider không đủ số dư",
    "http_403": "HTTP 403 — API key không có quyền hoặc bị giới hạn khu vực/dự án",
    "http_404": "HTTP 404 — sai Endpoint hoặc Model ID không tồn tại",
    "http_409": "HTTP 409 — xung đột trạng thái phía dịch vụ",
    "http_429": "HTTP 429 — hết quota/credit hoặc vượt giới hạn tốc độ",
    "http_5xx": "HTTP 5xx — máy chủ provider đang lỗi tạm thời",
    "http_error": "HTTP lỗi từ provider",
    "redirect_rejected": "Endpoint chuyển hướng bị chặn để bảo vệ API key",
    "timeout": "Quá thời gian chờ phản hồi từ provider",
    "network_error": "Không kết nối được mạng/TLS tới provider",
    "response_too_large": "Phản hồi provider vượt giới hạn 2MB",
    "invalid_response": "Phản hồi provider không đúng định dạng dự kiến",
    "empty_response": "Provider trả về nội dung rỗng",
    "unsafe_output": "Phản hồi model bị chặn vì chứa mẫu dữ liệu nhạy cảm",
    "gateway_auth": "OpenClaw từ chối xác thực hoặc quyền Gateway",
    "gateway_unavailable": "Không kết nối được OpenClaw Gateway",
    "gateway_timeout": "OpenClaw Gateway hết thời gian chờ",
    "gateway_protocol": "Gateway trả về dữ liệu hoặc phiên bản không tương thích",
    "gateway_policy": "OpenClaw agent chưa đạt kiểm tra chỉ sinh văn bản",
    "gateway_failed": "OpenClaw báo lượt chạy thất bại",
    "gateway_cancelled": "Lượt chạy OpenClaw đã bị hủy",
    "gateway_unknown": "Chưa xác định kết quả OpenClaw sau khi gửi. Kiểm tra lượt chạy trước khi thử lại",
}


class ProviderError(RuntimeError):
    def __init__(self, message: str = "Model request failed", code: str | None = None):
        super().__init__(message)
        self.code = code if code in SAFE_PROVIDER_ERRORS else None


@dataclass(frozen=True)
class ModelSettings:
    provider: str
    base_url: str
    model: str
    api_key: str = field(repr=False)
    timeout: int = 60
    max_tokens: int = 2000
    route_revision: int = 0
    route_token_id: str | None = field(default=None, repr=False)
    extra_credentials: tuple[str, ...] = field(default=(), repr=False)
    oauth_refresh_required: bool = False

    @property
    def credentials(self):
        return (self.api_key, *self.extra_credentials)

    @classmethod
    def from_env(cls, environ=None):
        environ=os.environ if environ is None else environ
        provider = environ.get("LLM_PROVIDER", "openai").strip()
        if provider not in {"openai", "openai-compatible", "vilao"}:
            raise ConfigurationError("Unsupported LLM_PROVIDER")
        if provider == "openai":
            base_url = "https://api.openai.com/v1"
            key = environ.get("LLM_API_KEY") or environ.get("OPENAI_API_KEY", "")
            model = environ.get("LLM_MODEL") or environ.get("OPENAI_MODEL", "")
        elif provider == "vilao":
            base_url = VILAO_BASE_URL
            key = environ.get(VILAO_CHAT_KEY, "")
            model = environ.get("LLM_MODEL", "")
            if not key or key != key.strip():
                raise ConfigurationError("Configure a Vilao Chat API key")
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
        if (len(model)>200 or len(base_url)>2000 or any(ord(c)<32 or ord(c)==127 for c in model+base_url)
                or any(not 32<=ord(c)<=126 for c in key)):
            raise ConfigurationError('Invalid model configuration text')
        from fastapi import HTTPException
        from aibotmanh.sensitive import reject_secrets
        try:
            from aibotmanh.sensitive import SECRET_NAMES
            reject_secrets(model+'\n'+unquote(base_url),configured=[environ.get(name,'') for name in SECRET_NAMES])
        except HTTPException:
            raise SensitiveConfigurationError('Sensitive credential detected in model identifier or endpoint') from None
        owner=environ.get('APP_TOKEN','')
        if len(owner)>=16 and owner in key:
            raise ConfigurationError('Workspace owner token cannot be used as a provider credential')
        if key.casefold().startswith(('postgresql://', 'postgres://')):
            raise ConfigurationError('A database URL cannot be used as a provider credential')
        coding_key=environ.get('CODING_GITHUB_TOKEN','')
        if re.search(r'(?:gh[pousr]_[A-Za-z0-9_]{25,}|github_pat_[A-Za-z0-9_]{25,})',key) or (len(coding_key)>=16 and coding_key in key):
            raise ConfigurationError('GitHub credential cannot be used as a provider credential')
        if any(len(secret) >= 16 and secret in key for secret in
               (environ.get('AIBOTMANH_OAUTH_VAULT_KEY','').rstrip('='),
                environ.get('AIBOTMANH_PROVIDER_VAULT_KEY','').rstrip('='),
                environ.get('AIBOTMANH_GOOGLE_CLIENT_SECRET',''), environ.get('AIBOTMANH_BRIDGE_GITHUB_TOKEN',''))):
            raise ConfigurationError('Vault key, OAuth client secret or bridge credential cannot be used as a provider credential')
        gateway_key = environ.get('OPENCLAW_GATEWAY_TOKEN', '')
        if len(gateway_key) >= 16 and gateway_key in key:
            raise ConfigurationError('OpenClaw Gateway token cannot be used as a provider credential')
        coding_vilao_key = environ.get("VILAO_API_KEY", "")
        if coding_vilao_key and coding_vilao_key in key:
            raise ConfigurationError("Use a dedicated API key for Chat; the Vilao Coding key is separate")
        vilao_chat_key = environ.get(VILAO_CHAT_KEY, "")
        if provider != "vilao" and vilao_chat_key and vilao_chat_key in key:
            raise ConfigurationError("The Vilao Chat key requires the fixed Vilao provider")
        if provider == "vilao":
            other_keys = (environ.get(name, "") for name in
                          ("OPENAI_API_KEY", "AIBOTMANH_OPENAI_API_KEY", "AIBOTMANH_GEMINI_API_KEY"))
            if any(other_key and other_key in key for other_key in other_keys):
                raise ConfigurationError("Use a dedicated API key for Vilao Chat")
        if not key and not is_loopback:
            raise ConfigurationError("Configure model API key for remote provider")
        timeout, max_tokens = read_limits(environ)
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
        headers = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "AIBotManh/1.2"}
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
                raise ProviderError("Response exceeds limit", "response_too_large")
            try:
                body = json.loads(raw)
                message = body["choices"][0]["message"]
                content = message.get("content")
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
                raise ProviderError("Invalid provider JSON", "invalid_response") from error
            if isinstance(content, list):
                content = "\n".join(
                    part["text"] for part in content
                    if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"].strip()
                )
            self.last_usage = normalized_usage(body.get('usage'))
            if not isinstance(content, str) or not content.strip():
                raise ProviderError("Empty or non-text model response", "empty_response")
            return content
        except ProviderError:
            raise
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            if status in (301, 302, 303, 307, 308):
                code = "redirect_rejected"
            elif status in (400, 401, 402, 403, 404, 429):
                code = f"http_{status}"
            elif 500 <= status < 600:
                code = "http_5xx"
            else:
                code = "http_error"
            raise ProviderError("Model request failed", code) from error
        except TimeoutError as error:
            raise ProviderError("Model request timed out", "timeout") from error
        except urllib.error.URLError as error:
            code = "timeout" if isinstance(error.reason, TimeoutError) else "network_error"
            raise ProviderError("Model network request failed", code) from error
        except Exception as error:
            raise ProviderError("Model request failed", "invalid_response") from error


def create_provider(settings: ModelSettings) -> DraftProvider:
    if settings.provider in ('vertex', 'chatgpt'):
        from aibotmanh.oauth_providers import ChatGPTResponsesProvider, VertexProvider
        return VertexProvider(settings) if settings.provider == 'vertex' else ChatGPTResponsesProvider(settings)
    return ChatCompletionsProvider(settings)
