"""Bounded secret-pattern and local Markdown-link checks; never prints secret values."""

import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "provider_api_key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}"),
    "aws_access_key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "telegram_bot_token": re.compile(r"\b[0-9]{6,16}:[A-Za-z0-9_-]{30,100}\b"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
}
WEBSITE_LINK_EXAMPLES = {
    ("third_party/marketingskills/skills/site-architecture/SKILL.md", "/features/analytics"),
}


def main():
    completed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                               cwd=ROOT, check=True, capture_output=True)
    paths = sorted(set(p for p in completed.stdout.decode("utf-8").split("\0") if p))
    problems = []
    scanned = 0
    for name in paths:
        path = ROOT / name
        if not path.is_file():
            continue
        basename = path.name.casefold()
        if basename == ".env" or (basename.startswith(".env.") and basename != ".env.example"):
            problems.append({"file": name, "kind": "environment_file"})
            continue
        if path.suffix.casefold() in {".db", ".pem", ".key", ".pfx", ".log", ".sqlite", ".sqlite3"}:
            problems.append({"file": name, "kind": "sensitive_artifact"})
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        for kind, pattern in PATTERNS.items():
            if pattern.search(text):
                problems.append({"file": name, "kind": kind})
        if path.suffix == ".md":
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if target.startswith(("https:", "http:", "mailto:", "#")) or (name, target) in WEBSITE_LINK_EXAMPLES:
                    continue
                target = unquote(target.split("#")[0])
                if target and not (path.parent / target).exists():
                    problems.append({"file": name, "kind": "broken_local_link", "target": target})
    print(json.dumps({"scanned_text_files": scanned, "problems": problems,
                      "scope": "Working-tree candidate files; limited patterns, not full-history or entropy secret detection"}, indent=2))
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
