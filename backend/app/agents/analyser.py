"""Analyser Agent: evaluates and synthesizes gathered information."""

from __future__ import annotations

from typing import Tuple

from app.agents.base import BaseAgent
from app.core.llm_client import llm_client
from app.models.schemas import ContextPayload


ANALYSER_SYSTEM_PROMPT = """You are a Research Analyser agent. Your job is to evaluate and synthesize information that has been gathered by another agent.

Your responsibilities:
- Identify the most significant and relevant points from the gathered information
- Find patterns, connections, and contradictions
- Assess the reliability and importance of different pieces of information
- Draw preliminary conclusions based on the evidence
- Highlight gaps in the information or areas of uncertainty

Output format:
- Start with a brief summary of what you're analyzing (1-2 sentences)
- List 3-5 key findings as bullet points (start each with "- ")
- Provide a short synthesis paragraph explaining how the findings connect
- Note any limitations or uncertainties
- Keep your response under 500 words

Be analytical and critical. Your job is to make sense of the raw information, not just repeat it."""


class AnalyserAgent(BaseAgent):
    """Evaluates and synthesizes information from the Gatherer."""

    @property
    def role_name(self) -> str:
        return "Analyser"

    async def execute(self, context: ContextPayload) -> Tuple[str, int]:
        """Analyse the gathered information."""
        user_prompt = self._build_context_summary(context)

        response = await llm_client.complete(
            system_prompt=ANALYSER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.4,
            max_tokens=1200,
        )

        return response["content"], response["total_tokens"]
