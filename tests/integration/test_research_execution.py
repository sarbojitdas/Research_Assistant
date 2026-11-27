from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.apps.services.research import execution_service
from src.research_assistant.orchestrator.research_orchestrator import (
    ResearchPlanResult,
)
from src.schemas.research_plan import ResearchPlan


def _plan() -> ResearchPlan:
    return ResearchPlan.model_validate(
        {
            "topic": "Mocked planner topic",
            "objective": "Validate execution plan persistence behavior.",
            "research_questions": [
                {
                    "question_id": "q1",
                    "question": "What should the first question establish?",
                    "objective": "Establish a validated first finding.",
                },
                {
                    "question_id": "q2",
                    "question": "What should the second question establish?",
                    "objective": "Establish a validated second finding.",
                },
            ],
            "subtopics": [
                {
                    "title": "Execution testing",
                    "description": "Test plan persistence and status lifecycle.",
                    "related_questions": ["q1", "q2"],
                }
            ],
            "search_queries": ["mocked first query", "mocked second query"],
            "research_methodology": "Use a mocked orchestrator and inspect persisted state.",
            "expected_outcomes": ["A persisted structured plan"],
        }
    )


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _FakeSession:
    """Small async-session double for lifecycle and race-path tests."""

    def __init__(self, *, fail_plan_commit: bool = False) -> None:
        self.user_id = uuid4()
        self.task_id = uuid4()
        self.execution_id = uuid4()
        now = datetime.now(timezone.utc)
        self.task = SimpleNamespace(id=self.task_id, user_id=self.user_id, status="queued")
        self.execution = SimpleNamespace(
            id=self.execution_id,
            task_id=self.task_id,
            status="queued",
            started_at=None,
            completed_at=None,
            error_message=None,
            generated_plan=None,
            provider_name=None,
            model_name=None,
            planner_duration_ms=None,
            created_at=now,
            updated_at=now,
        )
        self.current_execution = self.execution
        self.persisted_status = "queued"
        self.persisted_task_status = "queued"
        self.calls = 0
        self.commits = 0
        self.fail_plan_commit = fail_plan_commit
        self.cancel_during_planning = False

    async def execute(self, statement):
        self.calls += 1
        if self.calls % 2:
            return _Result(self.task)
        if self.cancel_during_planning and self.calls >= 4:
            cancelled = SimpleNamespace(**vars(self.current_execution))
            cancelled.status = "cancelled"
            cancelled.completed_at = datetime.now(timezone.utc)
            self.current_execution = cancelled
            return _Result(cancelled)
        return _Result(self.current_execution)

    async def commit(self):
        self.commits += 1
        if self.fail_plan_commit and self.commits == 2:
            raise RuntimeError("database details must not be persisted")
        self.persisted_status = self.current_execution.status
        self.persisted_task_status = self.task.status

    async def rollback(self):
        self.current_execution.status = self.persisted_status
        self.task.status = self.persisted_task_status
        if self.persisted_status != "completed":
            self.current_execution.generated_plan = None

    async def refresh(self, instance):
        return None


def _result() -> ResearchPlanResult:
    return ResearchPlanResult(
        plan=_plan(), provider="gemini", model="gemini/test", duration_ms=9
    )


@pytest.mark.asyncio
async def test_execution_persists_plan_and_completes(monkeypatch) -> None:
    db = _FakeSession()

    async def plan_research_task(**kwargs):
        assert kwargs["user_id"] == db.user_id
        assert kwargs["task_id"] == db.task_id
        assert db.persisted_status == "running"
        assert db.persisted_task_status == "running"
        return _result()

    monkeypatch.setattr(execution_service, "plan_research_task", plan_research_task)
    execution = await execution_service.execute_research_execution(
        db, db.user_id, db.task_id, db.execution_id
    )

    assert execution is db.execution
    assert execution.status == "completed"
    assert execution.generated_plan["search_queries"] == _plan().search_queries
    assert execution.provider_name == "gemini"
    assert execution.model_name == "gemini/test"
    assert execution.planner_duration_ms == 9
    assert execution.started_at is not None
    assert execution.completed_at is not None
    assert db.task.status == "completed"


@pytest.mark.asyncio
async def test_late_planner_result_does_not_overwrite_cancellation(monkeypatch) -> None:
    db = _FakeSession()
    db.cancel_during_planning = True

    async def plan_research_task(**kwargs):
        # Simulate a concurrent request committing cancellation while Gemini runs.
        db.persisted_status = "cancelled"
        db.persisted_task_status = "cancelled"
        db.task.status = "cancelled"
        return _result()

    monkeypatch.setattr(execution_service, "plan_research_task", plan_research_task)
    execution = await execution_service.execute_research_execution(
        db, db.user_id, db.task_id, db.execution_id
    )

    assert execution.status == "cancelled"
    assert execution.generated_plan is None
    assert db.persisted_status == "cancelled"
    assert db.persisted_task_status == "cancelled"


@pytest.mark.asyncio
async def test_plan_persistence_failure_marks_execution_failed(monkeypatch) -> None:
    db = _FakeSession(fail_plan_commit=True)

    async def plan_research_task(**kwargs):
        return _result()

    monkeypatch.setattr(execution_service, "plan_research_task", plan_research_task)
    with pytest.raises(RuntimeError, match="database details"):
        await execution_service.execute_research_execution(
            db, db.user_id, db.task_id, db.execution_id
        )

    assert db.persisted_status == "failed"
    assert db.persisted_task_status == "failed"
    assert db.execution.error_message == "Research planning failed due to an internal error."
