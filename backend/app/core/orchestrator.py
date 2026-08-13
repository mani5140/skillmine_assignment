"""
Orchestrator: decomposes user goals and delegates to specialist agents.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Callable

from app.core.config import settings
from app.core.llm_client import llm_client, LLMError
from app.models.schemas import (
    AgentRole,
    SubTask,
    SubTaskStatus,
    TaskState,
    TaskStatus,
)


DECOMPOSITION_PROMPT = ""\"You are an orchestrator for a research assistant system.
Given the user's goal, decompose it into 2-4 specific sub-tasks.

Available agents:
- gatherer: Searches for and collects relevant information on a topic.
- analyser: Evaluates and synthesizes information.
- writer: Produces clear, well-structured written output.

Rules:
- Each sub-task must specify exactly one agent.
- Order logically (gather before analyse, analyse before write).
- Final sub-task should be assigned to writer.

Respond with a JSON array: [{"description": "...", "agent": "gatherer|analyser|writer"}]
Respond ONLY with the JSON array.""\"


class Orchestrator:
    def __init__(self):
        self.max_steps = settings.MAX_STEPS
        self.token_budget = settings.TOKEN_BUDGET
        self.agent_registry: dict[AgentRole, Callable] = {}

    def register_agent(self, role: AgentRole, handler: Callable):
        self.agent_registry[role] = handler

    async def run(self, task: TaskState) -> TaskState:
        task.status = TaskStatus.RUNNING

        try:
            sub_tasks = await self._decompose_goal(task)
            task.sub_tasks = sub_tasks
        except LLMError as e:
            task.status = TaskStatus.FAILED
            task.final_result = f"Failed to decompose goal: {str(e)}"
            task.completed_at = datetime.utcnow()
            return task

        for sub_task in task.sub_tasks:
            if task.steps_taken >= self.max_steps:
                break
            if task.total_tokens_used >= self.token_budget:
                break

            handler = self.agent_registry.get(sub_task.assigned_agent)
            if not handler:
                sub_task.status = SubTaskStatus.FAILED
                sub_task.error = f"No handler for {sub_task.assigned_agent.value}"
                continue

            sub_task.status = SubTaskStatus.RUNNING
            try:
                result, tokens = await handler(task, sub_task.description)
                sub_task.status = SubTaskStatus.COMPLETED
                sub_task.result = result
                task.total_tokens_used += tokens
                task.steps_taken += 1
            except Exception as e:
                sub_task.status = SubTaskStatus.FAILED
                sub_task.error = str(e)
                task.steps_taken += 1

        completed = [st for st in task.sub_tasks if st.status == SubTaskStatus.COMPLETED]
        if completed:
            task.final_result = completed[-1].result
            task.status = TaskStatus.COMPLETED
        else:
            task.status = TaskStatus.FAILED
            task.final_result = "All sub-tasks failed."
        task.completed_at = datetime.utcnow()
        return task

    async def _decompose_goal(self, task: TaskState) -> list[SubTask]:
        response = await llm_client.complete(
            system_prompt=DECOMPOSITION_PROMPT,
            user_prompt=f"Goal: {task.goal}",
            temperature=0.3,
            max_tokens=1000,
        )
        task.total_tokens_used += response["total_tokens"]
        task.steps_taken += 1

        content = response["content"].strip()
        if content.startswith("`" + ""):
            content = content.split("\n", 1)[1] if "\n" in content else content[3:]
            content = content.rsplit("`" + "", 1)[0]

        items = json.loads(content)
        role_map = {"gatherer": AgentRole.GATHERER, "analyser": AgentRole.ANALYSER, "writer": AgentRole.WRITER}
        return [
            SubTask(description=item["description"], assigned_agent=role_map.get(item["agent"], AgentRole.GATHERER))
            for item in items
        ]
