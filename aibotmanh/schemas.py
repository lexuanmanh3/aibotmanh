"""Validated API inputs. Unknown fields and whitespace-only text fail closed."""

from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


MAX_ID = 2**63 - 1
PositiveId = Annotated[int, Field(gt=0, le=MAX_ID)]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", allow_inf_nan=False)

    @field_validator('*', mode='before')
    @classmethod
    def reject_null_text(cls, value):
        values = value if isinstance(value, (tuple, list)) else (value,)
        if any(isinstance(item, str) and '\x00' in item for item in values):
            raise ValueError('Text cannot contain null characters')
        return value


class CodingSettings(Input):
    enabled: bool = False
    daily_limit: int = Field(default=3,ge=1,le=10)


class CodingRequest(Input):
    instruction: str = Field(min_length=1,max_length=5000)
    paths: list[Annotated[str,Field(min_length=1,max_length=180)]] = Field(min_length=1,max_length=8)
    expected_base: str | None = Field(default=None, pattern=r'^[0-9a-f]{40}$')
    local_result: str | None = Field(default=None, min_length=1, max_length=24000)


class OpenClawSettings(Input):
    enabled: bool
    gateway_url: str = Field(min_length=1, max_length=100)
    agent_id: str = Field(default="", pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$|^$")
    model: str = Field(default="", max_length=150, pattern=r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_./:-]+$|^$")
    max_tokens: int = Field(default=2000, ge=1, le=2000)
    attested_text_only: bool = False


class OpenClawProbe(Input):
    gateway_url: str = Field(min_length=1, max_length=100)
    token: str | None = Field(default=None, min_length=24, max_length=512, repr=False)


class OpenClawAgentSpec(Input):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f]+$")
    model: str = Field(max_length=150, pattern=r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_./:-]+$")
    attested_text_only: Literal[True]


class OpenClawAgentUpdate(OpenClawAgentSpec):
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")


class OpenClawAgentDelete(Input):
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")
    confirm_agent_id: str = Field(pattern=r"^abm-p[0-9]{1,19}-[a-f0-9]{20}$")


class Project(Input):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=4000)


class Task(Input):
    project_id: PositiveId
    request: str = Field(min_length=1, max_length=10000)
    agent: Literal['content', 'research', 'seo', 'qa', 'design'] | None = None


class Memory(Input):
    project_id: PositiveId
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
    task_ids: list[PositiveId] = Field(default_factory=list, max_length=50)


class Pause(Input):
    paused: bool


class Budget(Input):
    request_limit: int = Field(ge=0, le=1000000)
    output_token_limit: int = Field(ge=0, le=1000000000)


class ToolPermission(Input):
    tool: Literal["draft.generate", "draft.accept", "external.publish", "knowledge.ingest", "knowledge.read", "mcp.read"]
    enabled: bool


class KnowledgeToolCheck(Input):
    agent_id: str = Field(pattern=r'^[a-z_]{2,32}$', description='Chọn từ agent_ids trong danh mục của công cụ.')
    query: str = Field(min_length=1, max_length=200,
                       description='Bỏ khoảng trắng hai đầu. Cần ký tự từ Unicode, không nhập khóa truy cập.')


KNOWLEDGE_CHECK_LIMIT = 5


class KnowledgeToolReceipt(Input):
    id: str = Field(pattern=r'^[0-9a-f]{32}$')
    tool_id: Literal['knowledge.read']
    tool_version: str = Field(pattern=r'^[1-9][0-9]*$')
    agent_id: str = Field(pattern=r'^[a-z_]{2,32}$')
    checked_at: float = Field(gt=0)
    status: Literal['passed']
    match_count: int = Field(ge=0, le=KNOWLEDGE_CHECK_LIMIT)


class ManagerRequest(Input):
    request: str = Field(min_length=1, max_length=10000)
    project_id: PositiveId | None = None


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


class ResearchSettings(Input):
    hosts: list[Annotated[str,Field(min_length=1,max_length=253)]] = Field(min_length=1,max_length=10)
    enabled: bool = False
    attestation: str = Field(min_length=1,max_length=2000)


class ResearchRun(Input):
    urls: list[Annotated[str,Field(min_length=1,max_length=2000)]] = Field(min_length=1,max_length=5)


class ChatMessage(Input):
    message: str = Field(min_length=1, max_length=10000)
    sheet_source_ids: list[Annotated[str, Field(pattern=r'^[a-f0-9]{32}$')]] = Field(default_factory=list, max_length=4)
