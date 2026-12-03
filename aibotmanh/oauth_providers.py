"""Text-only OAuth adapters. The router gates inference before budget reservation."""

import json
from time import monotonic

from aibotmanh.oauth_http import json_response, request
from aibotmanh.providers import ProviderError, normalized_usage


def _invalid():
    return ProviderError('Invalid provider response', 'invalid_response')


def _text(parts):
    text = '\n'.join(part for part in parts if isinstance(part, str) and part.strip())
    if not text:
        raise ProviderError('Provider returned no draft', 'empty_response')
    return text


class VertexProvider:
    def __init__(self, settings):
        self.settings = settings
        self.last_usage = None

    def generate(self, messages):
        settings = self.settings
        contents = [{'role': 'model' if message['role'] == 'assistant' else 'user',
                     'parts': [{'text': message['content']}]}
                    for message in messages if message['role'] != 'system']
        instructions = [{'text': message['content']} for message in messages if message['role'] == 'system']
        payload = {'contents': contents, 'generationConfig': {'maxOutputTokens': settings.max_tokens, 'candidateCount': 1}}
        if instructions:
            payload['systemInstruction'] = {'parts': instructions}
        body = json_response(settings.base_url + '/publishers/google/models/' + settings.model + ':generateContent',
                             {'Authorization': 'Bearer ' + settings.api_key, 'Content-Type': 'application/json'},
                             data=json.dumps(payload).encode(), timeout=settings.timeout)
        usage = body.get('usageMetadata')
        if isinstance(usage, dict):
            candidates = usage.get('candidatesTokenCount')
            thoughts = usage.get('thoughtsTokenCount', 0)
            output = None
            if all(type(value) is int and 0 <= value <= 2**63-1 for value in (candidates, thoughts)):
                output = candidates + thoughts
            self.last_usage = normalized_usage({'prompt_tokens': usage.get('promptTokenCount'),
                                                'completion_tokens': output, 'total_tokens': usage.get('totalTokenCount')})
        try:
            candidate = body['candidates'][0]
            if candidate['finishReason'] not in ('STOP', 'MAX_TOKENS'):
                raise ProviderError('Vertex response stopped before text completion', 'empty_response')
            return _text(part.get('text') for part in candidate['content']['parts'] if part.get('thought') is not True)
        except (KeyError, IndexError, AttributeError, TypeError):
            raise _invalid() from None


def _events(response, timeout):
    deadline = monotonic() + timeout
    pending = []
    remaining = 2000000
    while remaining > 0:
        if monotonic() > deadline:
            raise ProviderError('Provider stream timed out', 'timeout')
        line = response.readline(remaining + 1)
        remaining -= len(line)
        if remaining < 0:
            break
        if not line:
            return
        line = line.rstrip(b'\r\n')
        if line.startswith(b'data:'):
            pending.append(line[5:].lstrip())
        elif not line and pending:
            try:
                value = json.loads(b'\n'.join(pending))
                if not isinstance(value, dict):
                    raise ValueError()
            except (ValueError, RecursionError):
                raise _invalid() from None
            pending.clear()
            yield value
    raise ProviderError('Provider stream exceeds limit', 'response_too_large')


class ChatGPTResponsesProvider:
    """Official streaming format. Production routing remains blocked by the budget contract."""

    def __init__(self, settings):
        self.settings = settings
        self.last_usage = None

    def generate(self, messages):
        settings = self.settings
        payload = {'model': settings.model, 'store': False, 'stream': True,
                   'input': [message for message in messages if message['role'] != 'system']}
        instructions = '\n'.join(message['content'] for message in messages if message['role'] == 'system')
        if instructions:
            payload['instructions'] = instructions
        headers = {'Authorization': 'Bearer ' + settings.api_key, 'Content-Type': 'application/json',
                   'Accept': 'text/event-stream'}
        with request('https://api.openai.com/v1/responses', headers, data=json.dumps(payload).encode(),
                     timeout=settings.timeout) as response:
            for event in _events(response, settings.timeout):
                if event.get('type') in ('response.failed', 'response.incomplete', 'error'):
                    raise _invalid()
                if event.get('type') != 'response.completed':
                    continue
                try:
                    result = event['response']
                    if result['status'] != 'completed':
                        raise _invalid()
                    usage = result.get('usage')
                    if isinstance(usage, dict):
                        self.last_usage = normalized_usage({'prompt_tokens': usage.get('input_tokens'),
                                                            'completion_tokens': usage.get('output_tokens'),
                                                            'total_tokens': usage.get('total_tokens')})
                    return _text(part.get('text') for item in result['output'] if item.get('type') == 'message'
                                 for part in item['content'] if part.get('type') == 'output_text')
                except (KeyError, TypeError, AttributeError):
                    raise _invalid() from None
        raise _invalid()
