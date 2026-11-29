# AIBotManh V1
Local single-user MVP. Project management, task routing by keyword, scoped memory, explicit AI draft execution, review. Not an autonomous multi-agent runtime yet. No publishing, web research, scheduler or Zalo integration yet.

## Run
Python 3.11+.
```sh
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
pip install -r requirements.txt
export APP_TOKEN=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
echo "$APP_TOKEN"
# optionally set OPENAI_API_KEY and OPENAI_MODEL to an available Chat Completions model
uvicorn app:app --host 127.0.0.1 --port 8000
```
Windows PowerShell: activate `.venv\Scripts\Activate.ps1`, set `$env:APP_TOKEN` to a random secret, and use `$env:OPENAI_API_KEY` / `$env:OPENAI_MODEL`. Open http://127.0.0.1:8000 and enter APP_TOKEN. Never commit secrets. API use may cost money. Only bind localhost; do not expose to Internet. SQLite file is under data/; back it up privately. Running tasks interrupted by process termination need manual recovery (not yet implemented). Approving marks a draft approved, not published. Memory entries are manually confirmed, not automatically learned. See docs for target architecture.
