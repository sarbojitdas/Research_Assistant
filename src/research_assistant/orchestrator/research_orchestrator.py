"""Coordinates research planning and reports timing/provider metadata."""

from dataclasses import dataclass
from time import perf_counter
from typing import Literal

from src.apps.core.config import settings
from src.research_assistant.agents.planner_agents import (
    ResearchPlanValidationError,
    ResearchPlannerAgent,
)
from src.research_assistant.provider.gemini_provider import GeminiProvider
from src.research_assistant.provider.llm_provider import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMProvider,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from src.schemas.research_plan import ResearchPlan


class ResearchPlanningError(RuntimeError):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category


@dataclass(frozen=True)
class ResearchPlanResult:
    plan: ResearchPlan
    provider: Literal["gemini"]
    model: str
    duration_ms: int


class ResearchOrchestrator:
    def __init__(
        self,
        *,
        planner: ResearchPlannerAgent | None = None,
        provider: LLMProvider | None = None,
    ) -> None:
        if planner is not None and provider is not None:
            raise ValueError("provide either planner or provider, not both")
        if planner is None:
            try:
                selected_provider = provider or GeminiProvider.from_settings(settings)
            except LLMConfigurationError as exc:
                raise ResearchPlanningError(
                    "configuration", "Gemini is not configured"
                ) from exc
            planner = ResearchPlannerAgent(selected_provider)
        self._planner = planner
        self._model = getattr(provider, "model", settings.GEMINI_MODEL)

    async def create_plan(
        self, *, topic: str, objective: str, research_depth: str
    ) -> ResearchPlanResult:
        started = perf_counter()
        try:
            plan = await self._planner.create_plan(
                topic=topic,
                objective=objective,
                research_depth=research_depth,
            )
        except LLMAuthenticationError as exc:
            raise ResearchPlanningError("authentication", "Gemini credentials were rejected") from exc
        except LLMTimeoutError as exc:
            raise ResearchPlanningError("timeout", "Research planning timed out") from exc
        except LLMRateLimitError as exc:
            raise ResearchPlanningError("rate_limit", "Gemini rate limit exceeded") from exc
        except ResearchPlanValidationError as exc:
            raise ResearchPlanningError("validation", "Gemini returned an invalid research plan") from exc
        except LLMConfigurationError as exc:
            raise ResearchPlanningError("configuration", "Gemini is not configured") from exc
        except LLMProviderError as exc:
            raise ResearchPlanningError("provider", "Research planning provider failed") from exc

        return ResearchPlanResult(
            plan=plan,
            provider="gemini",
            model=self._model,
            duration_ms=max(0, round((perf_counter() - started) * 1000)),
        )
