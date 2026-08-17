"""Pydantic models for API request/response and internal state."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class AgentRole(str, Enum):
    ORCHESTRATOR = "orchestrator"
    GATHERER = "gatherer"
    ANALYSER = "analyser"
    WRITER = "writer"


class SubTaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


# --- Context & Handoff ---


class ContextPayload(BaseModel):
    """Bounded context passed between agents during handoffs."""

    goal: str = ""
    sub_task: str = ""
    gathered_info: list[str] = Field(default_factory=list)
    analysis: str = ""
    key_findings: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    token_count: int = 0

    def estimate_tokens(self) -> int:
        """Rough token estimate: ~4 chars per token."""
        text = self.goal + self.sub_task + self.analysis + " ".join(
            self.gathered_info + self.key_findings + self.constraints
        )
        return len(text) // 4

    def trim_to_budget(self, budget: int) -> "ContextPayload":
        """Trim gathered_info to stay within token budget."""
        current = self.estimate_tokens()
        if current <= budget:
            self.token_count = current
            return self

        # Trim oldest gathered info first
        while self.gathered_info and self.estimate_tokens() > budget:
            self.gathered_info.pop(0)

        # If still over, truncate analysis
        if self.estimate_tokens() > budget:
            max_chars = budget * 4 - len(self.goal) - len(self.sub_task)
            self.analysis = self.analysis[: max(0, max_chars)]

        self.token_count = self.estimate_tokens()
        return self


# --- Sub-task tracking ---


class SubTask(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    description: str
    assigned_agent: AgentRole
    status: SubTaskStatus = SubTaskStatus.PENDING
    result: str = ""
    error: str = ""
    retries: int = 0
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


# --- Coordination Trace ---


class TraceEvent(BaseModel):
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    agent: AgentRole
    event_type: str  # "delegated", "started", "completed", "failed", "retrying", "context_handoff"
    message: str
    context_snapshot: Optional[dict[str, Any]] = None
    token_usage: int = 0


# --- Task ---


class TaskCreate(BaseModel):
    goal: str
    human_in_the_loop: bool = False


class TaskRerun(BaseModel):
    goal: str
    human_in_the_loop: bool = False


class TaskResponse(BaseModel):
    id: str
    goal: str
    status: TaskStatus
    sub_tasks: list[SubTask] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    final_result: str = ""
    total_tokens_used: int = 0
    created_at: datetime
    completed_at: Optional[datetime] = None


class TaskState(BaseModel):
    """Internal mutable state for an active task."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    sub_tasks: list[SubTask] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    context: ContextPayload = Field(default_factory=ContextPayload)
    final_result: str = ""
    total_tokens_used: int = 0
    steps_taken: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


