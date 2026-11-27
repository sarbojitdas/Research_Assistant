"""Provider-neutral async LLM interface and error types."""

from abc import ABC, abstractmethod
from typing import Any


class LLMProviderError(RuntimeError):
    """Base class for sanitized LLM provider errors."""


class LLMConfigurationError(LLMProviderError):
    """Raised when a provider is not configured."""


class LLMAuthenticationError(LLMProviderError):
    """Raised when provider credentials are rejected."""


class LLMRateLimitError(LLMProviderError):
    """Raised when the provider continues to rate-limit after retries."""


class LLMTimeoutError(LLMProviderError):
    """Raised after provider calls exceed their configured timeout."""


class LLMResponseError(LLMProviderError):
    """Raised when the provider returns an unusable response."""


class LLMProvider(ABC):
    """Common asynchronous interface for text and structured JSON output."""

    @abstractmethod
    async def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        """Generate plain text from system and user instructions."""

    @abstractmethod
    async def generate_json(
        self, *, system_prompt: str, user_prompt: str
    ) -> dict[str, Any]:
        """Generate and parse a JSON object."""
