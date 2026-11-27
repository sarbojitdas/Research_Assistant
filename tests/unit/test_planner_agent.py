import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from litellm.exceptions import APIConnectionError, AuthenticationError, RateLimitError
from pydantic import ValidationError

from src.research_assistant.agents.planner_agents import (
    ResearchPlanValidationError,
    ResearchPlannerAgent,
)
from src.research_assistant.orchestrator.research_orchestrator import (
    ResearchOrchestrator,
    ResearchPlanningError,
)
from src.research_assistant.provider import gemini_provider
from src.research_assistant.provider.gemini_provider import GeminiProvider
from src.research_assistant.provider.llm_provider import (
    LLMAuthenticationError,
    LLMProvider,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from src.schemas.research_plan import ResearchPlan


def valid_plan_data() -> dict[str, Any]:
    return {
        "topic": "Agentic AI",
        "objective": "Understand current developments in Agentic AI",
        "research_questions": [
            {
                "question_id": "q1",
                "question": "What defines an agentic AI system?",
                "objective": "Identify common capabilities and boundaries.",
                "priority": 1,
            },
            {
                "question_id": "q2",
                "question": "Which frameworks support agentic systems?",
                "objective": "Compare framework design and use cases.",
            },
        ],
        "subtopics": [
            {
                "title": "Agent architectures",
                "description": "Common designs for planning and tool use.",
                "related_questions": ["q1", "q2"],
            }
        ],
        "search_queries": [
            "agentic AI system architecture",
            "agentic AI frameworks comparison",
        ],
        "research_methodology": "Review primary documentation and recent surveys, then compare claims.",
        "expected_outcomes": ["A comparison of system capabilities and frameworks"],
    }


def completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


class FakeProvider(LLMProvider):
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.system_prompt = ""
        self.user_prompt = ""

    async def generate_text(self, *, system_prompt: str, user_prompt: str) -> str:
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        return json.dumps(self.response)

    async def generate_json(
        self, *, system_prompt: str, user_prompt: str
    ) -> dict[str, Any]:
        self.system_prompt = system_prompt
        self.user_prompt = user_prompt
        return self.response


def test_research_plan_schema_validates_and_applies_priority_default() -> None:
    plan = ResearchPlan.model_validate(valid_plan_data())
    assert plan.topic == "Agentic AI"
    assert plan.research_questions[1].priority == 3


def test_research_plan_schema_rejects_missing_fields() -> None:
    with pytest.raises(ValidationError):
        ResearchPlan.model_validate({"topic": "Agentic AI"})


def test_research_plan_schema_rejects_duplicate_questions_and_unknown_references() -> None:
    data = valid_plan_data()
    data["research_questions"][1]["question_id"] = "q1"
    with pytest.raises(ValidationError, match="identifiers must be unique"):
        ResearchPlan.model_validate(data)

    data = valid_plan_data()
    data["subtopics"][0]["related_questions"] = ["missing"]
    with pytest.raises(ValidationError, match="known question identifiers"):
        ResearchPlan.model_validate(data)


async def test_gemini_provider_parses_mocked_json(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return completion(json.dumps(valid_plan_data()))

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    provider = GeminiProvider(api_key="test-secret", model="gemini/test", max_retries=0)

    result = await provider.generate_json(system_prompt="system", user_prompt="user")

    assert result["topic"] == "Agentic AI"
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert calls[0]["api_key"] == "test-secret"
    assert calls[0]["num_retries"] == 0


async def test_gemini_provider_rejects_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        return completion("not-json")

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    provider = GeminiProvider(api_key="test-secret", model="gemini/test", max_retries=0)

    with pytest.raises(LLMResponseError, match="invalid JSON"):
        await provider.generate_json(system_prompt="system", user_prompt="user")


async def test_gemini_authentication_failure_is_sanitized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_acompletion(**kwargs: Any) -> None:
        raise AuthenticationError("rejected test key", "gemini", "gemini/test")

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    provider = GeminiProvider(api_key="do-not-log-this", model="gemini/test", max_retries=3)

    with pytest.raises(LLMAuthenticationError) as error:
        await provider.generate_text(system_prompt="system", user_prompt="user")
    assert "do-not-log-this" not in str(error.value)


async def test_gemini_timeout_and_retry_are_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        nonlocal calls
        calls += 1
        raise asyncio.TimeoutError

    async def no_wait(delay: float) -> None:
        return None

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(gemini_provider.asyncio, "sleep", no_wait)
    provider = GeminiProvider(
        api_key="test-secret", model="gemini/test", timeout=0.1, max_retries=2
    )

    with pytest.raises(LLMTimeoutError):
        await provider.generate_text(system_prompt="system", user_prompt="user")
    assert calls == 3


async def test_gemini_retries_transient_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def fake_acompletion(**kwargs: Any) -> SimpleNamespace:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise APIConnectionError("temporary", "gemini", "gemini/test")
        return completion("ready")

    async def no_wait(delay: float) -> None:
        return None

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(gemini_provider.asyncio, "sleep", no_wait)
    provider = GeminiProvider(api_key="test-secret", model="gemini/test", max_retries=1)

    assert await provider.generate_text(system_prompt="system", user_prompt="user") == "ready"
    assert calls == 2


async def test_gemini_rate_limit_is_reported_after_bounded_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    async def fake_acompletion(**kwargs: Any) -> None:
        nonlocal calls
        calls += 1
        raise RateLimitError("rate limited", "gemini", "gemini/test")

    async def no_wait(delay: float) -> None:
        return None

    monkeypatch.setattr(gemini_provider.litellm, "acompletion", fake_acompletion)
    monkeypatch.setattr(gemini_provider.asyncio, "sleep", no_wait)
    provider = GeminiProvider(api_key="test-secret", model="gemini/test", max_retries=1)

    with pytest.raises(LLMRateLimitError):
        await provider.generate_text(system_prompt="system", user_prompt="user")
    assert calls == 2


async def test_orchestrator_classifies_rate_limit_and_missing_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RateLimitedProvider(FakeProvider):
        async def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
            raise LLMRateLimitError("rate limited")

    with pytest.raises(ResearchPlanningError) as rate_error:
        await ResearchOrchestrator(provider=RateLimitedProvider({})).create_plan(
            topic="Agentic AI",
            objective="Understand current developments",
            research_depth="standard",
        )
    assert rate_error.value.category == "rate_limit"

    def missing_provider(cls, config=None):
        raise LLMConfigurationError("GEMINI_API_KEY is not configured")

    monkeypatch.setattr(GeminiProvider, "from_settings", classmethod(missing_provider))
    with pytest.raises(ResearchPlanningError) as config_error:
        ResearchOrchestrator()
    assert config_error.value.category == "configuration"


async def test_planner_agent_returns_validated_plan_and_maps_existing_depth() -> None:
    provider = FakeProvider(valid_plan_data())
    agent = ResearchPlannerAgent(provider)

    result = await agent.create_plan(
        topic=" Agentic AI ",
        objective=" Understand current developments ",
        research_depth="deep",
    )

    assert isinstance(result, ResearchPlan)
    assert "Depth: comprehensive" in provider.user_prompt
    assert "Return exactly one JSON object" in provider.system_prompt


async def test_planner_agent_reports_missing_required_output() -> None:
    agent = ResearchPlannerAgent(FakeProvider({"topic": "Agentic AI"}))
    with pytest.raises(ResearchPlanValidationError):
        await agent.create_plan(
            topic="Agentic AI", objective="Understand current developments", research_depth="basic"
        )


async def test_orchestrator_returns_plan_and_execution_metadata() -> None:
    provider = FakeProvider(valid_plan_data())
    result = await ResearchOrchestrator(provider=provider).create_plan(
        topic="Agentic AI",
        objective="Understand current developments",
        research_depth="standard",
    )

    assert result.plan.topic == "Agentic AI"
    assert result.provider == "gemini"
    assert result.duration_ms >= 0


async def test_orchestrator_normalizes_authentication_failure() -> None:
    class FailingProvider(FakeProvider):
        async def generate_json(self, *, system_prompt: str, user_prompt: str) -> dict[str, Any]:
            raise LLMAuthenticationError("invalid credentials")

    with pytest.raises(ResearchPlanningError) as error:
        await ResearchOrchestrator(provider=FailingProvider({})).create_plan(
            topic="Agentic AI",
            objective="Understand current developments",
            research_depth="standard",
        )
    assert error.value.category == "authentication"
