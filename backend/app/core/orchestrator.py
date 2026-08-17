"""
Orchestrator: decomposes a user goal into sub-tasks, delegates to specialist agents,
manages context handoffs, enforces termination and budget limits, and assembles the final result.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import AsyncGenerator, Callable

from app.core.config import settings
from app.core.llm_client import llm_client, LLMError
from app.models.schemas import (
    AgentRole,
    ContextPayload,
    SubTask,
    SubTaskStatus,
    TaskState,
    TaskStatus,
    TraceEvent,
)


DECOMPOSITION_PROMPT = """You are an orchestrator for a research assistant system.
Given the user's goal, decompose it into 2-4 specific sub-tasks that should be performed by specialist agents.

Available agents:
- gatherer: Searches for and collects relevant information on a topic. Good for finding facts, data, sources.
- analyser: Evaluates and synthesizes information. Good for identifying patterns, comparing viewpoints, drawing conclusions.
- writer: Produces clear, well-structured written output. Good for composing briefings, summaries, reports.

Rules:
- Each sub-task must specify exactly one agent to handle it.
- Sub-tasks should be ordered logically (gather before analyse, analyse before write).
- Keep sub-tasks focused and actionable.
- If the goal is simple, 2 sub-tasks may suffice. If complex, use up to 4.
- The final sub-task should almost always be assigned to 'writer' to produce the final output.

Respond with a JSON array of objects, each with:
- "description": what the sub-task should accomplish
- "agent": one of "gatherer", "analyser", "writer"

Example response:
[
  {"description": "Gather key facts and recent developments about quantum computing", "agent": "gatherer"},
  {"description": "Analyse the gathered information to identify the 3 most significant breakthroughs", "agent": "analyser"},
  {"description": "Write a concise 300-word briefing summarizing the findings", "agent": "writer"}
]

Respond ONLY with the JSON array, no other text."""


class Orchestrator:
    """
    Coordinates the multi-agent research pipeline.

    Responsibilities:
    - Decompose user goal into sub-tasks
    - Delegate each sub-task to the correct specialist agent
    - Pass bounded context between agents at each handoff
    - Enforce max steps, token budget, and timeouts
    - Emit trace events for transparency
    - Handle failures with retries and graceful degradation
    """

    def __init__(self, agent_registry: dict[AgentRole, Callable] | None = None):
        self.max_steps = settings.MAX_STEPS
        self.max_retries = settings.MAX_RETRIES
        self.token_budget = settings.TOKEN_BUDGET
        self.agent_registry = agent_registry or {}
        self.human_in_the_loop = False
        self._approval_event: asyncio.Event | None = None
        self._approval_decision: bool = True
        self._cancelled = False

    def register_agent(self, role: AgentRole, handler: Callable):
        """Register a specialist agent handler."""
        self.agent_registry[role] = handler

    def approve_step(self):
        """Signal approval for the pending step (human-in-the-loop)."""
        self._approval_decision = True
        if self._approval_event:
            self._approval_event.set()

    def reject_step(self):
        """Signal rejection for the pending step (human-in-the-loop)."""
        self._approval_decision = False
        if self._approval_event:
            self._approval_event.set()

    def cancel(self):
        """Cancel the running task."""
        self._cancelled = True
        # Also unblock any pending approval
        if self._approval_event:
            self._approval_decision = False
            self._approval_event.set()

    async def run(
        self, task: TaskState, emit: Callable[[TraceEvent], None] | None = None
    ) -> TaskState:
        """
        Execute the full orchestration pipeline for a task.

        Args:
            task: The TaskState to execute.
            emit: Optional callback to emit trace events in real-time (for SSE streaming).

        Returns:
            The updated TaskState with results and trace.
        """
        task.status = TaskStatus.RUNNING

        def _emit(event: TraceEvent):
            task.trace.append(event)
            if emit:
                emit(event)

        _emit(
            TraceEvent(
                agent=AgentRole.ORCHESTRATOR,
                event_type="started",
                message=f"Orchestrator received goal: {task.goal}",
            )
        )

        # Step 1: Decompose the goal into sub-tasks
        try:
            sub_tasks = await self._decompose_goal(task, _emit)
            task.sub_tasks = sub_tasks
        except LLMError as e:
            _emit(
                TraceEvent(
                    agent=AgentRole.ORCHESTRATOR,
                    event_type="failed",
                    message=f"Failed to decompose goal: {str(e)}",
                )
            )
            task.status = TaskStatus.FAILED
            task.final_result = f"Unable to process your request. The system could not decompose the goal: {str(e)}"
            task.completed_at = datetime.utcnow()
            return task

        # Step 2: Execute sub-tasks sequentially, passing context
        task.context = ContextPayload(goal=task.goal)

        for sub_task in task.sub_tasks:
            # Check if cancelled
            if self._cancelled:
                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="cancelled",
                        message="Task cancelled by user.",
                    )
                )
                sub_task.status = SubTaskStatus.SKIPPED
                continue

            # Check step limit
            if task.steps_taken >= self.max_steps:
                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="failed",
                        message=f"Max steps ({self.max_steps}) reached. Stopping.",
                    )
                )
                sub_task.status = SubTaskStatus.SKIPPED
                continue

            # Check token budget
            if task.total_tokens_used >= self.token_budget:
                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="failed",
                        message=f"Token budget ({self.token_budget}) exhausted. Stopping.",
                    )
                )
                sub_task.status = SubTaskStatus.SKIPPED
                continue

            # Human-in-the-loop: wait for approval before executing
            if self.human_in_the_loop:
                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="waiting_approval",
                        message=f"Waiting for approval to run: [{sub_task.assigned_agent.value}] {sub_task.description}",
                        context_snapshot={
                            "sub_task_id": sub_task.id,
                            "agent": sub_task.assigned_agent.value,
                            "description": sub_task.description,
                        },
                    )
                )

                # Wait for user decision
                self._approval_event = asyncio.Event()
                self._approval_decision = True
                try:
                    await asyncio.wait_for(self._approval_event.wait(), timeout=300)
                except asyncio.TimeoutError:
                    _emit(
                        TraceEvent(
                            agent=AgentRole.ORCHESTRATOR,
                            event_type="failed",
                            message="Approval timeout (5 min). Skipping remaining steps.",
                        )
                    )
                    sub_task.status = SubTaskStatus.SKIPPED
                    continue
                finally:
                    self._approval_event = None

                if not self._approval_decision:
                    _emit(
                        TraceEvent(
                            agent=AgentRole.ORCHESTRATOR,
                            event_type="skipped",
                            message=f"Step rejected by user: {sub_task.description[:60]}",
                        )
                    )
                    sub_task.status = SubTaskStatus.SKIPPED
                    continue

                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="approved",
                        message=f"Step approved. Proceeding with {sub_task.assigned_agent.value}.",
                    )
                )

            # Delegate to the appropriate agent
            await self._execute_subtask(task, sub_task, _emit)

        # Step 3: Assemble the final result
        task = self._assemble_result(task, _emit)
        return task

    async def _decompose_goal(
        self, task: TaskState, _emit: Callable
    ) -> list[SubTask]:
        """Use LLM to decompose the user's goal into sub-tasks."""
        _emit(
            TraceEvent(
                agent=AgentRole.ORCHESTRATOR,
                event_type="decomposing",
                message="Decomposing goal into sub-tasks...",
            )
        )

        response = await llm_client.complete(
            system_prompt=DECOMPOSITION_PROMPT,
            user_prompt=f"Goal: {task.goal}",
            temperature=0.3,
            max_tokens=1000,
        )

        task.total_tokens_used += response["total_tokens"]
        task.steps_taken += 1

        # Parse the JSON response
        content = response["content"].strip()
        # Handle markdown code blocks
        if content.startswith("```"):
            content = content.split("\n", 1)[1] if "\n" in content else content[3:]
            content = content.rsplit("```", 1)[0]

        try:
            items = json.loads(content)
        except json.JSONDecodeError:
            raise LLMError("Failed to parse decomposition response as JSON")

        sub_tasks = []
        for item in items:
            agent_str = item.get("agent", "gatherer")
            role_map = {
                "gatherer": AgentRole.GATHERER,
                "analyser": AgentRole.ANALYSER,
                "writer": AgentRole.WRITER,
            }
            role = role_map.get(agent_str, AgentRole.GATHERER)

            sub_tasks.append(
                SubTask(
                    description=item.get("description", ""),
                    assigned_agent=role,
                )
            )

        _emit(
            TraceEvent(
                agent=AgentRole.ORCHESTRATOR,
                event_type="decomposed",
                message=f"Goal decomposed into {len(sub_tasks)} sub-tasks: "
                + ", ".join(f"[{st.assigned_agent.value}] {st.description[:50]}..." for st in sub_tasks),
            )
        )

        return sub_tasks

    async def _execute_subtask(
        self, task: TaskState, sub_task: SubTask, _emit: Callable
    ):
        """Execute a single sub-task with retry logic."""
        agent_role = sub_task.assigned_agent
        handler = self.agent_registry.get(agent_role)

        if handler is None:
            sub_task.status = SubTaskStatus.FAILED
            sub_task.error = f"No handler registered for agent: {agent_role.value}"
            _emit(
                TraceEvent(
                    agent=AgentRole.ORCHESTRATOR,
                    event_type="failed",
                    message=sub_task.error,
                )
            )
            return

        # Prepare context for this agent
        task.context.sub_task = sub_task.description
        context_for_agent = task.context.trim_to_budget(
            self.token_budget - task.total_tokens_used
        )

        # Emit delegation event with context snapshot
        _emit(
            TraceEvent(
                agent=AgentRole.ORCHESTRATOR,
                event_type="delegated",
                message=f"Delegating to {agent_role.value}: {sub_task.description}",
                context_snapshot={
                    "goal": context_for_agent.goal,
                    "sub_task": context_for_agent.sub_task,
                    "gathered_items": len(context_for_agent.gathered_info),
                    "has_analysis": bool(context_for_agent.analysis),
                    "token_count": context_for_agent.token_count,
                },
            )
        )

        sub_task.status = SubTaskStatus.RUNNING
        sub_task.started_at = datetime.utcnow()

        # Retry loop with exponential backoff
        for attempt in range(self.max_retries + 1):
            try:
                _emit(
                    TraceEvent(
                        agent=agent_role,
                        event_type="started",
                        message=f"{agent_role.value} starting (attempt {attempt + 1}): {sub_task.description[:60]}",
                    )
                )

                result, tokens_used = await handler(context_for_agent)

                # Success
                sub_task.status = SubTaskStatus.COMPLETED
                sub_task.result = result
                sub_task.completed_at = datetime.utcnow()
                sub_task.retries = attempt
                task.total_tokens_used += tokens_used
                task.steps_taken += 1

                # Update context with this agent's output (handoff)
                self._update_context(task, agent_role, result)

                _emit(
                    TraceEvent(
                        agent=agent_role,
                        event_type="completed",
                        message=f"{agent_role.value} completed successfully. Tokens used: {tokens_used}",
                        token_usage=tokens_used,
                    )
                )

                # Emit context handoff event
                _emit(
                    TraceEvent(
                        agent=AgentRole.ORCHESTRATOR,
                        event_type="context_handoff",
                        message=f"Context updated after {agent_role.value}. "
                        f"Total tokens used: {task.total_tokens_used}/{self.token_budget}",
                        context_snapshot={
                            "gathered_items": len(task.context.gathered_info),
                            "has_analysis": bool(task.context.analysis),
                            "key_findings": len(task.context.key_findings),
                            "context_tokens": task.context.estimate_tokens(),
                        },
                    )
                )
                return

            except LLMError as e:
                sub_task.retries = attempt + 1
                if attempt < self.max_retries and e.retryable:
                    wait = 2 ** (attempt + 1)
                    _emit(
                        TraceEvent(
                            agent=agent_role,
                            event_type="retrying",
                            message=f"{agent_role.value} failed (attempt {attempt + 1}), retrying in {wait}s: {str(e)}",
                        )
                    )
                    await asyncio.sleep(wait)
                else:
                    sub_task.status = SubTaskStatus.FAILED
                    sub_task.error = str(e)
                    sub_task.completed_at = datetime.utcnow()
                    task.steps_taken += 1
                    _emit(
                        TraceEvent(
                            agent=agent_role,
                            event_type="failed",
                            message=f"{agent_role.value} failed permanently after {attempt + 1} attempts: {str(e)}",
                        )
                    )
                    return

            except Exception as e:
                sub_task.status = SubTaskStatus.FAILED
                sub_task.error = str(e)
                sub_task.completed_at = datetime.utcnow()
                task.steps_taken += 1
                _emit(
                    TraceEvent(
                        agent=agent_role,
                        event_type="failed",
                        message=f"{agent_role.value} encountered unexpected error: {str(e)}",
                    )
                )
                return

    def _update_context(self, task: TaskState, agent_role: AgentRole, result: str):
        """Update the shared context after an agent completes (handoff)."""
        if agent_role == AgentRole.GATHERER:
            # Gatherer adds to gathered_info
            task.context.gathered_info.append(result)
        elif agent_role == AgentRole.ANALYSER:
            # Analyser sets the analysis and extracts key findings
            task.context.analysis = result
            # Extract bullet points as key findings
            findings = [
                line.strip().lstrip("•-* ")
                for line in result.split("\n")
                if line.strip().startswith(("•", "-", "*", "1", "2", "3", "4", "5"))
            ]
            task.context.key_findings = findings[:5]  # Keep top 5
        elif agent_role == AgentRole.WRITER:
            # Writer's output becomes the final result
            task.final_result = result

        # Trim context to stay within budget
        remaining_budget = self.token_budget - task.total_tokens_used
        task.context.trim_to_budget(max(remaining_budget, 500))

    def _assemble_result(self, task: TaskState, _emit: Callable) -> TaskState:
        """Assemble the final result and set task status."""
        completed = [
            st for st in task.sub_tasks if st.status == SubTaskStatus.COMPLETED
        ]
        failed = [st for st in task.sub_tasks if st.status == SubTaskStatus.FAILED]
        skipped = [st for st in task.sub_tasks if st.status == SubTaskStatus.SKIPPED]

        if task.final_result:
            # Writer produced a result
            if failed or skipped:
                task.status = TaskStatus.PARTIAL
                task.final_result += (
                    f"\n\n---\nNote: {len(failed)} sub-task(s) failed and "
                    f"{len(skipped)} were skipped. The result may be incomplete."
                )
            else:
                task.status = TaskStatus.COMPLETED
        elif completed:
            # No writer result, but some work was done
            task.status = TaskStatus.PARTIAL
            task.final_result = (
                "The system completed some sub-tasks but could not produce a final written result.\n\n"
                "Partial findings:\n"
                + "\n".join(f"- {st.result[:200]}" for st in completed)
            )
        else:
            task.status = TaskStatus.FAILED
            task.final_result = (
                "The system was unable to complete any sub-tasks for this goal. "
                "Errors: " + "; ".join(st.error for st in failed if st.error)
            )

        task.completed_at = datetime.utcnow()

        _emit(
            TraceEvent(
                agent=AgentRole.ORCHESTRATOR,
                event_type="completed",
                message=f"Task {task.status.value}. "
                f"Completed: {len(completed)}, Failed: {len(failed)}, Skipped: {len(skipped)}. "
                f"Total tokens: {task.total_tokens_used}",
            )
        )

        return task


