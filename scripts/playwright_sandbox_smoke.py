"""Linux smoke test with system Chromium and Python Playwright (tested on 1.62.0)."""

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Route, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://aibotmanh.test"
FILES = {
    "/": ROOT / "index.html",
    "/assets/app.js": ROOT / "web/app.js",
    "/assets/styles.css": ROOT / "web/styles.css",
}


def serve_fixture(route: Route) -> None:
    url = route.request.url
    path = FILES.get(urlsplit(url).path)
    if url.startswith(ORIGIN + "/") and path:
        route.fulfill(path=path)
    else:
        route.abort()


def main() -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path="/usr/lib/chromium/chromium",
            chromium_sandbox=True,
            args=["--disable-setuid-sandbox", "--disable-gpu", "--lang=en-US"],
        )
        try:
            page = browser.new_page()
            page.goto("chrome://sandbox")
            status = page.locator("body").inner_text()
            print(browser.version, status, sep="\n")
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

            page.route("**/*", serve_fixture)
            page.goto(ORIGIN + "/")
            expect(page.locator("#login h1")).to_have_text("AIBotManh")
            expect(page.locator("#token")).to_be_visible()
            page.locator("#connect").click()
            expect(page.locator("#token")).to_be_focused()
            print("PASS: local login form rejects empty token")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
