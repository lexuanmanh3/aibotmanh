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


class Memory(Input):
    project_id: int = Field(gt=0)
    content: str = Field(min_length=1, max_length=4000)


class Review(Input):
    action: Literal["approve", "revise"]
    feedback: str = Field(default="", max_length=4000)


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
