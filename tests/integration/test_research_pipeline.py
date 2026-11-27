from types import SimpleNamespace
from uuid import uuid4
from typing import Any

import pytest

from src.apps.db.models.research_task_model import ResearchTask
from src.apps.services.research import research_service
from src.schemas.research_plan import ResearchPlan


def _plan() -> ResearchPlan:
    return ResearchPlan.model_validate(
        {
            "topic": "Climate adaptation",
            "objective": "Compare urban adaptation strategies.",
            "research_questions": [
                {
                    "question_id": "q1",
                    "question": "Which strategies reduce urban heat?",
                    "objective": "Identify interventions and evaluation methods.",
                },
                {
                    "question_id": "q2",
                    "question": "How are adaptation outcomes measured?",
                    "objective": "Compare common indicators.",
                },
            ],
            "subtopics": [
                {
                    "title": "Urban heat",
                    "description": "Interventions and measurement of heat reduction.",
                    "related_questions": ["q1", "q2"],
                }
            ],
            "search_queries": ["urban heat adaptation strategies", "urban adaptation metrics"],
            "research_methodology": "Compare primary city reports and peer-reviewed evaluations.",
            "expected_outcomes": ["A comparative research outline"],
        }
    )


async def test_research_service_scopes_task_and_passes_task_fields_to_orchestrator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, task_id = uuid4(), uuid4()
    task = ResearchTask(
        id=task_id,
        user_id=user_id,
        title="Climate adaptation",
        research_query="Compare urban adaptation strategies.",
        research_depth="deep",
        output_format="detailed_report",
    )
    lookup: dict[str, Any] = {}

    async def get_task(*, db: Any, user_id: Any, task_id: Any) -> ResearchTask:
        lookup.update(user_id=user_id, task_id=task_id)
        return task

    class FakeOrchestrator:
        async def create_plan(self, **kwargs: Any) -> SimpleNamespace:
            lookup["planner_arguments"] = kwargs
            return SimpleNamespace(plan=_plan(), provider="gemini", model="test", duration_ms=1)

    monkeypatch.setattr(research_service, "get_research_task", get_task)
    result = await research_service.plan_research_task(
        db=object(),
        user_id=user_id,
        task_id=task_id,
        orchestrator=FakeOrchestrator(),  # type: ignore[arg-type]
    )

    assert result is not None
    assert result.plan.topic == "Climate adaptation"
    assert lookup["user_id"] == user_id
    assert lookup["task_id"] == task_id
    assert lookup["planner_arguments"] == {
        "topic": task.title,
        "objective": task.research_query,
        "research_depth": task.research_depth,
    }


async def test_research_service_returns_none_for_unowned_or_missing_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def missing_task(**kwargs: Any) -> None:
        return None

    monkeypatch.setattr(research_service, "get_research_task", missing_task)
    result = await research_service.plan_research_task(
        db=object(), user_id=uuid4(), task_id=uuid4(), orchestrator=object()  # type: ignore[arg-type]
    )
    assert result is None
