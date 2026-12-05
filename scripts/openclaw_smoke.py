"""Run the browser suite against a separately reviewed OpenClaw 2026.12.2 installation.

The Gateway is real. The model is a labeled HTTP fixture that rejects tool definitions.
This script installs nothing and uses a fresh state directory and credentials.
"""

import argparse
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
VERSION = "2026.12.2"
ANSWER = "OPENCLAW O03 MODEL FIXTURE"


class ModelFixture(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if data.get("tools"):
            self.send_error(400)
            return
        if "SLOW O03 FIXTURE" in json.dumps(data):
            time.sleep(12)
        usage = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
        result = {"id": "o03-fixture", "created": 1, "model": "o03"}
        with suppress(BrokenPipeError, ConnectionResetError):
            self.send_response(200)
            if data.get("stream"):
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                result["object"] = "chat.completion.chunk"
                for choices in (
                    [{"index": 0, "delta": {"role": "assistant", "content": ANSWER}, "finish_reason": None}],
                    [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                ):
                    self.wfile.write(("data: " + json.dumps({**result, "choices": choices}) + "\n\n").encode())
                self.wfile.write(("data: " + json.dumps({**result, "choices": [], "usage": usage}) + "\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n")
            else:
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({
                    **result, "object": "chat.completion", "usage": usage,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": ANSWER},
                                 "finish_reason": "stop"}],
                }).encode())

    def log_message(self, *args):
        pass


def fixture_config(port, model_port, workspace):
    model = {"primary": "fixture/o03", "fallbacks": []}
    return {
        "gateway": {"mode": "local", "port": port, "bind": "loopback", "auth": {"mode": "token"},
                    "controlUi": {"enabled": False}},
        "models": {"mode": "replace", "providers": {"fixture": {
            "baseUrl": f"http://127.0.0.1:{model_port}/v1", "api": "openai-completions",
            "apiKey": "o03-fixture-only", "request": {"allowPrivateNetwork": True},
            "models": [{"id": "o03", "name": "O03 fixture", "contextWindow": 200000, "maxTokens": 64}],
        }}},
        "agents": {"defaults": {"workspace": str(workspace), "skipBootstrap": True, "model": model},
                   "entries": {"main": {"default": True, "skills": [], "model": model}}},
        "tools": {"deny": ["*"], "toolSearch": False},
        "plugins": {"enabled": False},
        "skills": {"allowBundled": []},
        "cron": {"enabled": False},
    }


def wait_ready(process, port):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline and process.poll() is None:
        try:
            with opener.open(f"http://127.0.0.1:{port}/readyz", timeout=1) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.25)
    raise RuntimeError("Fixture Gateway did not become ready")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("openclaw_entry", type=Path, help="Path to the reviewed package's openclaw.mjs")
    args = parser.parse_args()
    entry = args.openclaw_entry.resolve(strict=True)
    version = json.loads(entry.with_name("package.json").read_text(encoding="utf-8")).get("version")
    if version != VERSION:
        raise SystemExit(f"Expected reviewed OpenClaw {VERSION}")
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node is unavailable")
    with tempfile.TemporaryDirectory(prefix="aibotmanh-o03-") as temp, \
            ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture) as model:
        service = threading.Thread(target=model.serve_forever, daemon=True)
        service.start()
        with socket.socket() as port_probe:
            port_probe.bind(("127.0.0.1", 0))
            port = port_probe.getsockname()[1]
        base = Path(temp)
        state = base / "gateway"
        state.mkdir()
        config = state / "openclaw.json"
        config.write_text(json.dumps(fixture_config(port, model.server_port, base / "workspace")), encoding="utf-8")
        common_env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TMP", "TEMP")
                      if key in os.environ}
        connection = dict(OPENCLAW_GATEWAY_TOKEN=secrets.token_hex(24),
                          OPENCLAW_GATEWAY_URL=f"ws://127.0.0.1:{port}")
        gateway_env = dict(common_env, **connection, HOME=temp, USERPROFILE=temp,
                           OPENCLAW_STATE_DIR=str(state), OPENCLAW_CONFIG_PATH=str(config), NODE_ENV="production")
        gateway = subprocess.Popen([node, str(entry), "gateway", "run"], env=gateway_env, cwd=temp,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_ready(gateway, port)
            # Chrome keeps the current OS user context and uses a temporary browser profile.
            user_home = {key: os.environ[key] for key in ("HOME", "USERPROFILE") if key in os.environ}
            browser_env = dict(common_env, **connection, **user_home, AIBOTMANH_OPENCLAW_SMOKE="1",
                               OPENCLAW_TIMEOUT_SECONDS="20", OPENCLAW_AGENT_ADMIN_ENABLED="1")
            if browser := os.getenv("AIBOTMANH_TEST_BROWSER"):
                browser_env["AIBOTMANH_TEST_BROWSER"] = browser
            subprocess.run([node, "scripts/browser_smoke.cjs"], cwd=ROOT, env=browser_env, check=True)
        finally:
            gateway.terminate()
            try:
                gateway.wait(10)
            except subprocess.TimeoutExpired:
                gateway.kill()
                gateway.wait()
            model.shutdown()
            service.join()


if __name__ == "__main__":
    main()
