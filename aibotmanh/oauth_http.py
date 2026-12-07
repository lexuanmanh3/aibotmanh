"""Fixed-endpoint callers share bounded HTTPS transport without proxies or redirects."""

from contextlib import contextmanager
import http.client
import json
import urllib.error
import urllib.request

from aibotmanh.providers import NoRedirect, ProviderError


@contextmanager
def request(url, headers, *, data=None, timeout=15, error_response_codes=()):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(urllib.request.Request(url, headers=headers, data=data), timeout=timeout) as response:
            yield response
    except urllib.error.HTTPError as error:
        status = error.code
        if status in error_response_codes:
            with error:
                yield error
            return
        error.close()
        code = 'redirect_rejected' if 300 <= status < 400 else (
            f'http_{status}' if status in (400, 401, 402, 403, 404, 409, 429) else 'http_5xx' if status >= 500 else 'http_error')
        raise ProviderError('Provider request failed', code) from None
    except (TimeoutError, urllib.error.URLError, OSError) as error:
        reason = getattr(error, 'reason', error)
        code = 'timeout' if isinstance(reason, TimeoutError) else 'network_error'
        raise ProviderError('Provider transport failed', code) from None
    except http.client.HTTPException:
        raise ProviderError('Invalid provider HTTP response', 'invalid_response') from None


def json_response(url, headers, *, data=None, timeout=15, limit=2000000, error_response_codes=()):
    try:
        with request(url, headers, data=data, timeout=timeout, error_response_codes=error_response_codes) as response:
            raw = response.read(limit + 1)
            error_status = response.code if isinstance(response, urllib.error.HTTPError) else None
    except (OSError, http.client.HTTPException):
        raise ProviderError('Invalid provider HTTP response', 'invalid_response') from None
    if len(raw) > limit:
        raise ProviderError('Provider response exceeds limit', 'response_too_large')
    try:
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError()
        if error_status is not None and (value.get('ok') is not False or value.get('error_code') != error_status):
            raise ValueError()
        return value
    except (ValueError, RecursionError):
        raise ProviderError('Invalid provider response', 'invalid_response') from None
