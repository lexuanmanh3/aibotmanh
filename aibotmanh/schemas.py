"""Validated API inputs. Unknown fields and whitespace-only text fail closed."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Project(Input):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=4000)


class Task(Input):
    project_id: int = Field(gt=0)
    request: str = Field(min_length=1, max_length=10000)
    agent: Literal['content', 'research', 'seo', 'qa', 'design'] | None = None


class Memory(Input):
    project_id: int = Field(gt=0)
    content: str = Field(min_length=1, max_length=4000)


class Review(Input):
    action: Literal["approve", "revise"]
    feedback: str = Field(default="", max_length=4000)
    artifact_version_id: str | None = Field(default=None, min_length=1, max_length=64)
    approval_action: Literal["draft.accept", "publish"] = "draft.accept"
    destination: str = Field(default="workspace", min_length=1, max_length=500)
    expires_in_seconds: int = Field(default=86400, ge=1, le=604800)


class Credential(Input):
    label: str = Field(min_length=1, max_length=100)
    role: Literal["reader", "editor"] = "reader"


class Enqueue(Input):
    max_attempts: int = Field(default=3, ge=1, le=5)
    acknowledge_ambiguous_cost: bool = False


class Dependencies(Input):
    task_ids: list[int] = Field(default_factory=list, max_length=50)


class Pause(Input):
    paused: bool


class Budget(Input):
    request_limit: int = Field(ge=0, le=1000000)
    output_token_limit: int = Field(ge=0, le=1000000000)


class ToolPermission(Input):
    tool: Literal["draft.generate", "draft.accept", "external.publish", "knowledge.ingest", "knowledge.read"]
    enabled: bool


class ManagerRequest(Input):
    request: str = Field(min_length=1, max_length=10000)
    project_id: int | None = Field(default=None, gt=0)


class KnowledgeVersion(Input):
    content: str = Field(min_length=1, max_length=200000)
    source_label: str = Field(min_length=1, max_length=500)
    source_url: str = Field(default='', max_length=2000)


class KnowledgeCreate(KnowledgeVersion):
    title: str = Field(min_length=1, max_length=200)
    kind: Literal['policy','preference','fact','reference'] = 'reference'
    expires_at: float | None = Field(default=None, gt=0)


class KnowledgeReview(Input):
    version_id: str = Field(min_length=1, max_length=64)
    decision: Literal['confirm','reject']
    attestation: str = Field(min_length=1, max_length=2000)


class KnowledgeRollback(Input):
    version_id: str = Field(min_length=1, max_length=64)
    attestation: str = Field(min_length=1, max_length=2000)
