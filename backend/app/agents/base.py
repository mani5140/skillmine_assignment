"""Base agent interface and shared utilities."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Tuple

from app.models.schemas import ContextPayload


class BaseAgent(ABC):
    """
    Abstract base for all specialist agents.

    Each agent receives a bounded ContextPayload and returns:
    - result (str): the agent's output text
    - tokens_used (int): total tokens consumed by this agent
    """

    @property
    @abstractmethod
    def role_name(self) -> str:
        """Human-readable role name."""
        ...

    @abstractmethod
    async def execute(self, context: ContextPayload) -> Tuple[str, int]:
        """
        Execute the agent's task.

        Args:
            context: Bounded context with goal, sub-task, and prior agent outputs.

        Returns:
            Tuple of (result_text, tokens_used)

        Raises:
            LLMError on failure (will be retried by orchestrator).
        """
        ...

    def _build_context_summary(self, context: ContextPayload) -> str:
        """Build a text summary of the context for the LLM prompt."""
        parts = [f"Overall goal: {context.goal}"]
        parts.append(f"Your specific task: {context.sub_task}")

        if context.gathered_info:
            parts.append(
                f"\nPreviously gathered information:\n"
                + "\n---\n".join(context.gathered_info[-3:])  # Only last 3 to bound
            )

        if context.analysis:
            parts.append(f"\nAnalysis so far:\n{context.analysis[:2000]}")

        if context.key_findings:
            parts.append(
                "\nKey findings:\n" + "\n".join(f"- {f}" for f in context.key_findings)
            )

        if context.constraints:
            parts.append(
                "\nConstraints:\n" + "\n".join(f"- {c}" for c in context.constraints)
            )

        return "\n\n".join(parts)
