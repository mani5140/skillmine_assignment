"""Thin wrapper around Groq API (OpenAI-compatible) with retry, timeout, and token tracking."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from groq import AsyncGroq, APIError, APIStatusError, RateLimitError, APITimeoutError, APIConnectionError

from app.core.config import settings

GROQ_BASE_URL = "https://api.groq.com/openai/v1"


class LLMError(Exception):
    """Raised when the LLM call fails after all retries."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class LLMClient:
    """Async Groq client with built-in retry, backoff, and token accounting."""

    def __init__(self):
        self._client: AsyncGroq | None = None
        self.model = settings.MODEL_NAME
        self.max_retries = settings.MAX_RETRIES
        self.timeout = settings.TIMEOUT_SECONDS

    @property
    def client(self) -> AsyncGroq:
        """Lazy-initialize the Groq client so the app can start without a key."""
        if self._client is None:
            api_key = settings.GROQ_API_KEY
            if not api_key:
                raise LLMError(
                    "GROQ_API_KEY is not set. Add it to your .env file.",
                    retryable=False,
                )
            self._client = AsyncGroq(api_key=api_key)
        return self._client

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2000,
    ) -> dict[str, Any]:
        """
        Call the LLM with retry and exponential backoff.

        Returns:
            dict with keys: content (str), prompt_tokens (int), completion_tokens (int), total_tokens (int)

        Raises:
            LLMError on final failure.
        """
        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = await asyncio.wait_for(
                    self.client.chat.completions.create(
                        model=self.model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        temperature=temperature,
                        max_tokens=max_tokens,
                    ),
                    timeout=self.timeout,
                )

                usage = response.usage
                return {
                    "content": response.choices[0].message.content or "",
                    "prompt_tokens": usage.prompt_tokens if usage else 0,
                    "completion_tokens": usage.completion_tokens if usage else 0,
                    "total_tokens": usage.total_tokens if usage else 0,
                }

            except RateLimitError as e:
                last_error = e
                # Exponential backoff: 2, 4, 8 seconds
                wait = 2 ** (attempt + 1)
                await asyncio.sleep(wait)

            except APITimeoutError as e:
                last_error = e
                wait = 2 ** attempt
                await asyncio.sleep(wait)

            except asyncio.TimeoutError as e:
                last_error = e
                wait = 2 ** attempt
                await asyncio.sleep(wait)

            except APIStatusError as e:
                last_error = e
                if e.status_code >= 500:
                    # Server error, retryable
                    wait = 2 ** (attempt + 1)
                    await asyncio.sleep(wait)
                else:
                    # Client error (4xx, not rate limit), not retryable
                    raise LLMError(
                        f"Groq API client error ({e.status_code}): {e.message}",
                        retryable=False,
                    ) from e

            except APIConnectionError as e:
                last_error = e
                wait = 2 ** attempt
                await asyncio.sleep(wait)

            except Exception as e:
                last_error = e
                raise LLMError(
                    f"Unexpected error calling LLM: {str(e)}", retryable=False
                ) from e

        raise LLMError(
            f"LLM call failed after {self.max_retries + 1} attempts: {str(last_error)}",
            retryable=True,
        )


# Singleton
llm_client = LLMClient()


