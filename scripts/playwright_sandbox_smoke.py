"""Linux integration test. Run with Python Playwright, Node 24 and the app .venv."""

import os
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check_api(api, base, token):
    def request(path, status=200, credential=token, data=None):
        headers = {"Authorization": f"Bearer {credential}"} if credential else {}
        response = api.fetch(base + path, method="GET" if data is None else "POST",
                             data=data, headers=headers, max_redirects=0)
        if response.status != status:
            raise RuntimeError(f"{path}: expected {status}, got {response.status}")
        return response

    request("/health", credential=None)
    request("/api/projects", 401, credential=None)
    request("/api/projects", 401, credential="invalid-fixture")
    request("/api/projects", 422, data={"name": " "})
    projects = request("/api/projects").json()
    if len(projects) != 1 or projects[0]["name"] != "VIMICRO":
        raise RuntimeError("Expected fresh fixture database")
    request(f"/api/tasks?project_id={projects[0]['id']}")
    print("PASS: liveness, authentication, validation, project and task APIs")


def run_fixture(base, temp):
    token = sys.stdin.readline().strip()
    profile = temp / "profile"
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            profile,
            executable_path="/usr/lib/chromium/chromium",
            chromium_sandbox=True,
            args=["--disable-setuid-sandbox", "--disable-gpu", "--lang=en-US", "--no-proxy-server", "--remote-debugging-port=0"],
        )
        try:
            page = context.new_page()
            page.goto("chrome://sandbox")
            status = page.locator("body").inner_text()
            print(context.browser.version, status, sep="\n")
            rows = {" ".join(line.split()) for line in status.splitlines()}
            required = {
                "Layer 1 Sandbox Namespace",
                "PID namespaces Yes",
                "Network namespaces Yes",
                "Seccomp-BPF sandbox Yes",
            }
            missing = required - rows
            if missing:
                raise RuntimeError(f"Missing Chromium sandbox checks: {sorted(missing)}")

            check_api(context.request, base, token)
            page.goto(base)
            expect(page.locator("#login h1")).to_have_text("AIBotManh")
            expect(page.locator("#token")).to_be_visible()
            page.locator("#connect").click()
            expect(page.locator("#token")).to_be_focused()
            print("PASS: local login form rejects empty token")
            page.fill("#token", token)
            page.click("#connect")
            expect(page.locator("#workspace")).to_be_visible()
            page.close()
            # Release the CDP suite only after sandbox, API and login checks pass.
            pending = temp / "pending-port"
            pending.write_bytes((profile / "DevToolsActivePort").read_bytes())
            sys.stdout.flush()
            pending.replace(temp / "verified-port")
            sys.stdin.read()
        finally:
            context.close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--fixture"]:
        run_fixture(sys.argv[2], Path(sys.argv[3]))
    else:
        env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
        env["PLAYWRIGHT_TEST_PYTHON"] = sys.executable
        raise SystemExit(subprocess.call(
            ["node", "scripts/browser_smoke.cjs", "--playwright"], cwd=ROOT, env=env
        ))
