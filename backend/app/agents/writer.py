"""Writer Agent: produces the final written output (briefing, summary, report)."""

from __future__ import annotations

from typing import Tuple

from app.agents.base import BaseAgent
from app.core.llm_client import llm_client
from app.models.schemas import ContextPayload


WRITER_SYSTEM_PROMPT = """You are a Research Writer agent. Your job is to produce a clear, well-structured final document based on gathered information and analysis.

Your responsibilities:
- Transform the analysis and findings into a polished, readable briefing
- Organize information logically with clear structure
- Write in a professional but accessible tone
- Ensure all key points from the analysis are represented
- Make the document self-contained (a reader shouldn't need the raw research)

Output format:
- Start with a clear title/heading for the briefing
- Include a brief introduction (1-2 sentences setting context)
- Present the main findings in well-organized sections or paragraphs
- End with a brief conclusion or key takeaway
- Keep the total length between 300-600 words
- Use markdown formatting (headers, bullets, bold) for readability

Write with confidence but note uncertainties where they exist. The goal is a document someone can read in 2-3 minutes and come away informed."""


class WriterAgent(BaseAgent):
    """Produces the final written briefing or report."""

    @property
    def role_name(self) -> str:
        return "Writer"

    async def execute(self, context: ContextPayload) -> Tuple[str, int]:
        """Write the final output based on analysis and gathered info."""
        user_prompt = self._build_context_summary(context)

        response = await llm_client.complete(
            system_prompt=WRITER_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            temperature=0.6,
            max_tokens=1500,
        )

        return response["content"], response["total_tokens"]
