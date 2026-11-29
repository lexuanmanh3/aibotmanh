"""Server-enforced owner and project credential authorization, independent of models."""

from dataclasses import dataclass
import hashlib
import os
import secrets

from fastapi import Header, HTTPException, Request

from aibotmanh.storage import connect


@dataclass(frozen=True)
class Principal:
    owner: bool
    project_id: int | None = None
    role: str = "owner"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_owner_token(authorization: str | None) -> bool:
    token = os.getenv("APP_TOKEN", "")
    if len(token.encode()) < 32 or token.startswith("replace-with-") or token != token.strip():
        raise HTTPException(503, "Configure APP_TOKEN with at least 32 bytes; use a random secret")
    return secrets.compare_digest((authorization or "").encode(), ("Bearer " + token).encode())


def authenticate(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    if check_owner_token(authorization):
        return Principal(owner=True)
    if authorization and authorization.startswith("Bearer "):
        with connect(request.app.state.db_path) as connection:
            row = connection.execute("""SELECT project_id,role FROM project_credentials
                       WHERE token_hash=? AND revoked_at IS NULL""", (token_hash(authorization[7:]),)).fetchone()
        if row:
            return Principal(owner=False, project_id=row["project_id"], role=row["role"])
    raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})


def authorize(principal: Principal, project_id: int, write: bool = False):
    if not principal.owner and principal.project_id != project_id:
        raise HTTPException(404, "Project not found")
    if write and not principal.owner and principal.role != "editor":
        raise HTTPException(403, "Project credential is read-only")


def owner_only(principal: Principal):
    if not principal.owner:
        raise HTTPException(403, "Owner permission required")
