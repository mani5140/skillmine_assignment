"""Pydantic models for the multi-agent system."""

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


class SubTask(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    description: str
    assigned_agent: AgentRole
    status: SubTaskStatus = SubTaskStatus.PENDING
    result: str = ""
    error: str = ""


class TaskCreate(BaseModel):
    goal: str


class TaskState(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    sub_tasks: list[SubTask] = Field(default_factory=list)
    final_result: str = ""
    total_tokens_used: int = 0
    steps_taken: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
