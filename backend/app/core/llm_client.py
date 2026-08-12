"""Wrapper around Groq API for LLM calls."""

from __future__ import annotations

import asyncio
from typing import Any

from groq import AsyncGroq

from app.core.config import settings


class LLMError(Exception):
    """Raised when the LLM call fails."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class LLMClient:
    """Async Groq client - basic version."""

    def __init__(self):
        self._client: AsyncGroq | None = None
        self.model = settings.MODEL_NAME

    @property
    def client(self) -> AsyncGroq:
        if self._client is None:
            api_key = settings.GROQ_API_KEY
            if not api_key:
                raise LLMError("GROQ_API_KEY is not set.", retryable=False)
            self._client = AsyncGroq(api_key=api_key)
        return self._client

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> dict[str, Any]:
        """Single LLM call without retry."""
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            usage = response.usage
            return {
                "content": response.choices[0].message.content or "",
                "prompt_tokens": usage.prompt_tokens if usage else 0,
                "completion_tokens": usage.completion_tokens if usage else 0,
                "total_tokens": usage.total_tokens if usage else 0,
            }
        except Exception as e:
            raise LLMError(f"LLM call failed: {str(e)}", retryable=False) from e


llm_client = LLMClient()
