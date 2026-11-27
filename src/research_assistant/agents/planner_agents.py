"""Research planning agent; provider transport remains separately injectable."""

from typing import Literal

from pydantic import ValidationError

from src.prompts.planner_prompts import SYSTEM_PROMPT, build_user_prompt
from src.research_assistant.provider.llm_provider import LLMProvider
from src.schemas.research_plan import ResearchPlan


ResearchDepth = Literal["basic", "intermediate", "comprehensive"]
StoredResearchDepth = Literal["quick", "standard", "deep"]

_DEPTH_ALIASES = {
    "quick": "basic",
    "standard": "intermediate",
    "deep": "comprehensive",
}


class ResearchPlanValidationError(ValueError):
    """The model response could not be validated as a research plan."""


class ResearchPlannerAgent:
    def __init__(self, provider: LLMProvider) -> None:
        self._provider = provider

    async def create_plan(
        self,
        *,
        topic: str,
        objective: str,
        research_depth: ResearchDepth | StoredResearchDepth = "intermediate",
    ) -> ResearchPlan:
        topic = topic.strip()
        objective = objective.strip()
        if not topic:
            raise ValueError("topic must not be empty")
        if not objective:
            raise ValueError("objective must not be empty")

        normalized_depth = _DEPTH_ALIASES.get(research_depth, research_depth)
        if normalized_depth not in ("basic", "intermediate", "comprehensive"):
            raise ValueError("unsupported research depth")

        prompt = build_user_prompt(
            topic=topic,
            objective=objective,
            research_depth=normalized_depth,
        )
        response = await self._provider.generate_json(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
        )
        try:
            return ResearchPlan.model_validate(response)
        except ValidationError as exc:
            raise ResearchPlanValidationError(
                "Gemini response did not match the research plan schema"
            ) from exc
