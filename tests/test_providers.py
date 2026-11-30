from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
import unittest
from unittest.mock import patch

from aibotmanh.providers import ChatCompletionsProvider, ConfigurationError, ModelSettings, ProviderError


class ProviderTests(unittest.TestCase):
    def config(self, **updates):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LLM_", "OPENAI_"))}
        env.update(LLM_PROVIDER="openai-compatible", LLM_BASE_URL="http://127.0.0.1:9999/v1", LLM_MODEL="test-fixture")
        env.update(updates)
        with patch.dict(os.environ, env, clear=True):
            return ModelSettings.from_env()

    def test_invalid_endpoints_and_provider_fail_closed(self):
        for url in ["http://example.com/v1", "file:///etc/passwd", "https://user:pass@example.com/v1", "https://example.com/v1?key=x", "https://example.com/#frag", "http://localhost.evil/v1", "http://127.0.0.1:bad/v1", ""]:
            with self.subTest(url=url), self.assertRaises(ConfigurationError):
                self.config(LLM_BASE_URL=url)
        with self.assertRaises(ConfigurationError):
            self.config(LLM_PROVIDER="unregistered")
        with self.assertRaises(ConfigurationError):
            self.config(LLM_TIMEOUT_SECONDS="999")

    def test_remote_requires_key_and_local_can_use_no_key(self):
        self.assertEqual(self.config().api_key, "")
        with self.assertRaises(ConfigurationError):
            self.config(LLM_BASE_URL="https://example.com/v1")
        self.assertEqual(self.config(LLM_BASE_URL="https://example.com/v1", LLM_API_KEY="test-only").api_key, "test-only")

    def test_configuration_metadata_never_accepts_credentials(self):
        secret='provider-config-test-only-'+'q'*32
        for updates in [dict(LLM_MODEL=secret),dict(LLM_BASE_URL='https://example.org/'+secret),dict(LLM_BASE_URL='https://example.org/'+''.join('%'+format(ord(c),'02x') for c in secret)),dict(LLM_API_KEY=secret)]:
            with self.subTest(fields=list(updates)),self.assertRaises(ConfigurationError) as caught:
                self.config(APP_TOKEN=secret,**updates)
            self.assertNotIn(secret,str(caught.exception))
        with self.assertRaises(ConfigurationError):
            ModelSettings.from_env({'APP_TOKEN':secret,'LLM_MODEL':secret,'LLM_PROVIDER':'openai-compatible','LLM_BASE_URL':'http://127.0.0.1:9999/v1'})

    def test_openai_legacy_config_and_generic_do_not_reuse_its_key(self):
        settings = self.config(LLM_PROVIDER="openai", LLM_MODEL="", OPENAI_MODEL="legacy-model", OPENAI_API_KEY="test-only")
        self.assertEqual(settings.model, "legacy-model")
        self.assertNotIn("test-only", repr(settings))
        self.assertEqual(settings.base_url, "https://api.openai.com/v1")
        self.assertEqual(self.config(OPENAI_API_KEY="must-not-leak").api_key, "")

    def test_real_loopback_http_protocol_and_redirect_rejection(self):
        """Real HTTP transport to a test server; this does not test AI capability."""
        observed = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                observed.append((self.path, self.headers.get("Authorization"), payload))
                if self.path.startswith("/redirect"):
                    self.send_response(307)
                    self.send_header("Location", "/sink/chat/completions")
                    self.end_headers()
                    return
                if self.path.startswith("/quota"):
                    self.send_response(429)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"PRIVATE-RAW-PROVIDER-BODY"}')
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if self.path.startswith("/parts"):
                    content = [{"type": "text", "text": "PART TEST FIXTURE ONLY"}]
                else:
                    content = None if self.path.startswith("/bad") else "TEST FIXTURE ONLY"
                self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            for provider, parameter in [("openai", "max_completion_tokens"), ("openai-compatible", "max_tokens")]:
                settings = ModelSettings(provider, base_url + "/v1", "fixture", "test-only")
                self.assertEqual(ChatCompletionsProvider(settings).generate([{"role": "user", "content": "fixture"}]), "TEST FIXTURE ONLY")
                self.assertIn(parameter, observed[-1][2])
                self.assertEqual(observed[-1][1], "Bearer test-only")
            self.assertEqual(ChatCompletionsProvider(ModelSettings("openai-compatible", base_url + "/parts", "fixture", "test-only")).generate([]), "PART TEST FIXTURE ONLY")
            for suffix, expected_code in [("/redirect", "redirect_rejected"), ("/bad", "empty_response"), ("/quota", "http_429")]:
                with self.assertRaises(ProviderError) as caught:
                    ChatCompletionsProvider(ModelSettings("openai-compatible", base_url + suffix, "fixture", "test-only")).generate([])
                self.assertEqual(caught.exception.code, expected_code)
                self.assertNotIn("PRIVATE-RAW-PROVIDER-BODY", str(caught.exception))
            self.assertFalse(any(path.startswith("/sink") for path, _, _ in observed))
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)
