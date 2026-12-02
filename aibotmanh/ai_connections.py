"""Project provider selection. Secrets stay in server environment; OAuth is gated."""
import base64
import hashlib
import os
import re
import secrets
from dataclasses import replace
from urllib.parse import quote
import urllib.request
import urllib.error

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from typing import Annotated, Literal
from pydantic import Field

from aibotmanh.auth import Principal, authenticate, authorize, owner_only
from aibotmanh.providers import ConfigurationError, ModelSettings, NoRedirect
from aibotmanh.schemas import Input
from aibotmanh.sensitive import reject_secrets
from aibotmanh.storage import connect

router = APIRouter(prefix="/api/ai-connections")
Identity = Annotated[Principal, Depends(authenticate)]
ProjectId = Annotated[int, Query(gt=0, le=2**63-1)]
Modes = Literal["legacy", "openai_key", "gemini_key", "chatgpt_oauth", "vertex_oauth", "disabled"]
KEYS = {"openai_key": "AIBOTMANH_OPENAI_API_KEY", "gemini_key": "AIBOTMANH_GEMINI_API_KEY"}
BLOCKED = {
    "chatgpt_oauth": "BLOCKED: verified OpenAI client registration, consent, token vault and Responses adapter required",
    "vertex_oauth": "BLOCKED: Google OAuth client, Cloud project/IAM, token vault and Vertex adapter required",
    "disabled": "AI disconnected for this project",
}


class Selection(Input):
    mode: Modes
    model: str = Field(default="", max_length=120)


def new_pkce():
    """Foundation only: callers must bind state/verifier to owner session, expiry and callback."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return {"state": secrets.token_urlsafe(32), "verifier": verifier, "challenge": challenge, "method": "S256"}


def read_selection(path, project_id):
    with connect(path) as db:
        if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "Project not found")
        row = db.execute("SELECT mode,model FROM ai_project_settings WHERE project_id=?", (project_id,)).fetchone()
    return dict(row) if row else {"mode": "legacy", "model": ""}


def save_selection(path, project_id, selection):
    model = selection.model
    if selection.mode in KEYS and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,119}", model):
        raise HTTPException(422, "Invalid model identifier")
    if selection.mode not in KEYS and model:
        raise HTTPException(422, "Model must be empty for this mode")
    reject_secrets(model, configured=[os.getenv(k, "") for k in (*KEYS.values(), "APP_TOKEN", "LLM_API_KEY", "OPENAI_API_KEY", "CODING_GITHUB_TOKEN", "CODEX_API_KEY")])
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone():
            raise HTTPException(404, "Project not found")
        db.execute("INSERT INTO ai_project_settings(project_id,mode,model) VALUES(?,?,?) ON CONFLICT(project_id) DO UPDATE SET mode=excluded.mode,model=excluded.model", (project_id, selection.mode, model))


def resolve_settings(path, project_id):
    selected = read_selection(path, project_id)
    mode = selected["mode"]
    if mode == "legacy":
        return ModelSettings.from_env()
    if mode not in KEYS:
        raise ConfigurationError(BLOCKED.get(mode, "Invalid project AI configuration"))
    key = os.getenv(KEYS[mode], "")
    if not key or key != key.strip():
        raise ConfigurationError("BLOCKED: provider API key is not configured")
    # Reuse the existing validated model/key boundary, including owner/PAT rejection.
    env = dict(os.environ)
    env.update(LLM_PROVIDER="openai" if mode == "openai_key" else "openai-compatible",
               LLM_API_KEY=key, LLM_MODEL=selected["model"])
    if mode == "gemini_key":
        env["LLM_BASE_URL"] = "https://generativelanguage.googleapis.com/v1beta/openai"
    settings = ModelSettings.from_env(env)
    return replace(settings, provider="gemini") if mode == "gemini_key" else settings


def status(path, project_id):
    selected = read_selection(path, project_id)
    try:
        settings = resolve_settings(path, project_id)
    except ConfigurationError:
        return {**selected, "configured": False, "status": "disconnected" if selected["mode"] == "disabled" else "blocked",
                "reason": BLOCKED.get(selected["mode"], "Missing or invalid provider/model configuration")}
    return {**selected, "configured": True, "status": "configured_unverified", "provider": settings.provider, "resolved_model": settings.model}


def probe(settings):
    """Metadata-only check, no generation; never forward credentials on redirects."""
    if settings.provider == "openai" and settings.base_url == "https://api.openai.com/v1":
        url = settings.base_url + "/models/" + quote(settings.model, safe="")
        headers = {"Authorization": "Bearer " + settings.api_key}
    elif settings.provider == "gemini":
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + quote(settings.model, safe="")
        headers = {"x-goog-api-key": settings.api_key}
    else:
        return {"status": "blocked", "reason": "Metadata check is not supported for this provider"}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=15) as response:
            if response.status == 200:
                return {"status": "metadata_verified", "reason": "Model metadata accessible; inference not tested"}
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        return {"status": "error", "reason": "Provider HTTP " + str(code)}
    except (OSError, urllib.error.URLError, ValueError):
        pass
    return {"status": "error", "reason": "Provider metadata check failed"}


@router.get("")
def get_connection(request: Request, project_id: ProjectId, principal: Identity):
    authorize(principal, project_id)
    return status(request.app.state.db_path, project_id)


@router.put("")
def put_connection(request: Request, project_id: ProjectId, principal: Identity, selection: Selection):
    authorize(principal, project_id, write=True)
    owner_only(principal)
    save_selection(request.app.state.db_path, project_id, selection)
    return status(request.app.state.db_path, project_id)


@router.delete("")
def disconnect(request: Request, project_id: ProjectId, principal: Identity):
    authorize(principal, project_id, write=True)
    owner_only(principal)
    save_selection(request.app.state.db_path, project_id, Selection(mode="disabled"))
    return status(request.app.state.db_path, project_id)


@router.post("/check")
def check_connection(request: Request, project_id: ProjectId, principal: Identity):
    authorize(principal, project_id)
    owner_only(principal)
    try:
        settings = resolve_settings(request.app.state.db_path, project_id)
    except ConfigurationError:
        return status(request.app.state.db_path, project_id)
    return probe(settings)
