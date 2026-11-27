"""Prompt construction for structured research planning."""

import json
from typing import Any

from src.schemas.research_plan import ResearchPlan


DEPTH_GUIDANCE = {
    "basic": "Use a compact plan with foundational, introductory questions.",
    "intermediate": "Balance foundational context with focused analytical questions.",
    "comprehensive": "Cover major perspectives, methods, limitations, and open questions.",
}

SYSTEM_PROMPT = """You are a research planner. Produce a plan, not research findings.
Use the supplied topic and objective. Break the work into distinct, answerable
questions; group them into useful subtopics; and propose concise search queries.
Do not assert unverified facts or invent findings. Avoid duplicate questions.
Return exactly one JSON object matching the provided JSON schema. Do not use
Markdown fences or add commentary outside the JSON object."""


def build_user_prompt(
    *,
    topic: str,
    objective: str,
    research_depth: str,
    schema: dict[str, Any] | None = None,
) -> str:
    guidance = DEPTH_GUIDANCE[research_depth]
    output_schema = schema or ResearchPlan.model_json_schema()
    return (
        f"Research topic:\n{topic.strip()}\n\n"
        f"Research objective:\n{objective.strip()}\n\n"
        f"Depth: {research_depth}\n{guidance}\n\n"
        "Return a JSON object conforming to this JSON Schema:\n"
        f"{json.dumps(output_schema, ensure_ascii=False)}"
    )
