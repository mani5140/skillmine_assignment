"""Gatherer Agent: collects relevant information on a topic."""

from __future__ import annotations

from typing import Tuple

from app.agents.base import BaseAgent
from app.core.llm_client import llm_client
from app.models.schemas import ContextPayload


GATHERER_SYSTEM_PROMPT = """You are a Research Gatherer agent. Your job is to collect relevant information on a given topic or question.

Your responsibilities:
- Identify the key aspects of the topic that need research
- Provide factual, relevant information organized clearly
- Include specific data points, dates, names, and sources where possible
- Cover multiple perspectives or angles on the topic
- Focus on recent and significant developments

Output format:
- Write in clear, structured paragraphs
- Use bullet points for lists of facts
- Include 4-8 key pieces of information
- Stay factual and objective — do not analyze or draw conclusions (that's another agent's job)
- Keep your response under 600 words

You have access to your training knowledge. Provide the most relevant and accurate information you can."""


class GathererAgent(BaseAgent):
    """Collects and organizes relevant information on a topic."""

    @property
    def role_name(self) -> str:
        return "Gatherer"

    async def execute(self, context: ContextPayload) -> Tuple[str, int]:
        """Gather information based on the context."""
        user_prompt = self._build_context_summary(context)

        response = await llm_client.complete(
            system_prompt=GATHERER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.5,
            max_tokens=1500,
        )

        return response["content"], response["total_tokens"]
