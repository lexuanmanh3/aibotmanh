"""Authenticated encryption for OAuth records. The key lives outside SQLite."""

import base64
import binascii
import json
import os
import re
import secrets

from aibotmanh.providers import ConfigurationError


class Vault:
    def __init__(self):
        encoded = os.getenv('AIBOTMANH_OAUTH_VAULT_KEY', '')
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            if not re.fullmatch(r'[A-Za-z0-9_-]{43}=?', encoded):
                raise ValueError()
            key = base64.b64decode(encoded.rstrip('=') + '=', altchars=b'-_', validate=True)
            if len(key) != 32 or encoded in (os.getenv('APP_TOKEN'), os.getenv('AIBOTMANH_GOOGLE_CLIENT_SECRET')):
                raise ValueError()
            self.cipher = AESGCM(key)
        except (ImportError, ValueError, binascii.Error):
            raise ConfigurationError('BLOCKED: configure the OAuth vault key and reviewed dependencies') from None

    @staticmethod
    def aad(kind, project_id, mode, binding):
        return f'aibotmanh:oauth:v1:{kind}:{project_id}:{mode}:{binding}'.encode('ascii')

    def seal(self, value, aad):
        nonce = secrets.token_bytes(12)
        plaintext = json.dumps(value, separators=(',', ':'), allow_nan=False).encode()
        return nonce + self.cipher.encrypt(nonce, plaintext, aad)

    def open(self, value, aad):
        from cryptography.exceptions import InvalidTag
        try:
            if not isinstance(value, bytes) or not 29 <= len(value) <= 131072:
                raise ValueError()
            decoded = json.loads(self.cipher.decrypt(value[:12], value[12:], aad))
            if not isinstance(decoded, dict):
                raise ValueError()
            return decoded
        except (InvalidTag, ValueError, RecursionError):
            raise ConfigurationError('BLOCKED: OAuth vault record cannot be unlocked') from None
