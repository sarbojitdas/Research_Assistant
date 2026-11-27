"""Gemini-backed LLM provider implemented through LiteLLM."""

import asyncio
import json
from collections.abc import Mapping
from typing import Any

import litellm
from litellm.exceptions import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    PermissionDeniedError,
    RateLimitError,
    Timeout,
)
from pydantic import SecretStr

from src.apps.core.config import Settings, settings
from src.research_assistant.provider.llm_provider import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMProvider,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)


_RETRYABLE_ERRORS = (APIConnectionError, InternalServerError, RateLimitError)


class GeminiProvider(LLMProvider):
    """Asynchronous Gemini provider with bounded retries and sanitized errors."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        if not 0 <= max_retries <= 5:
            raise ValueError("max_retries must be between 0 and 5")
        self._api_key = SecretStr(api_key)
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    @classmethod
    def from_settings(cls, config: Settings | None = None) -> "GeminiProvider":
        config = config or settings
        api_key = config.GEMINI_API_KEY
        if api_key is None:
            raise LLMConfigurationError("GEMINI_API_KEY is not configured")
        return cls(
            api_key=api_key.get_secret_value(),
            model=config.GEMINI_MODEL,
            timeout=config.GEMINI_TIMEOUT,
            max_retries=config.GEMINI_MAX_RETRIES,
        )

    async def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        response = await self._completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=False,
        )
        return self._extract_text(response)

    async def generate_json(
        self, *, system_prompt: str, user_prompt: str
    ) -> dict[str, Any]:
        response = await self._completion(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=True,
        )
        content = self._extract_text(response).strip()
        if content.startswith("```"):
            content = content.removeprefix("```json").removeprefix("```")
            content = content.removesuffix("```").strip()
        try:
            value = json.loads(content)
        except (json.JSONDecodeError, TypeError) as exc:
            raise LLMResponseError("Gemini returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise LLMResponseError("Gemini JSON response must be an object")
        return value

    async def _completion(
        self, *, system_prompt: str, user_prompt: str, json_mode: bool
    ) -> Any:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        for attempt in range(self.max_retries + 1):
            try:
                options: dict[str, Any] = {
                    "model": self.model,
                    "api_key": self._api_key.get_secret_value(),
                    "messages": messages,
                    "timeout": self.timeout,
                    # Retries are managed here so total attempts are predictable.
                    "num_retries": 0,
                }
                if json_mode:
                    options["response_format"] = {"type": "json_object"}
                return await asyncio.wait_for(
                    litellm.acompletion(**options), timeout=self.timeout
                )
            except (AuthenticationError, PermissionDeniedError) as exc:
                raise LLMAuthenticationError(
                    "Gemini rejected the configured credentials"
                ) from exc
            except (Timeout, asyncio.TimeoutError, TimeoutError) as exc:
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                    continue
                raise LLMTimeoutError("Gemini request timed out") from exc
            except RateLimitError as exc:
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                    continue
                raise LLMRateLimitError("Gemini rate limit exceeded after retries") from exc
            except _RETRYABLE_ERRORS as exc:
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                    continue
                raise LLMProviderError("Gemini request failed after retries") from exc
            except Exception as exc:
                # Do not include provider exception text: SDK errors can contain
                # request details and must never leak credentials into logs/API errors.
                raise LLMProviderError("Gemini request failed") from exc
        raise LLMProviderError("Gemini request failed")

    async def _backoff(self, attempt: int) -> None:
        await asyncio.sleep(min(0.25 * (2**attempt), 2.0))

    @staticmethod
    def _extract_text(response: Any) -> str:
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, KeyError, TypeError) as exc:
            raise LLMResponseError("Gemini returned an empty response") from exc

        if isinstance(content, str):
            return content
        if isinstance(content, list):
            chunks: list[str] = []
            for item in content:
                text = item.get("text") if isinstance(item, Mapping) else getattr(item, "text", None)
                if isinstance(text, str):
                    chunks.append(text)
            if chunks:
                return "".join(chunks)
        raise LLMResponseError("Gemini returned a non-text response")
