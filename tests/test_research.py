from uuid import UUID

from httpx import AsyncClient

from src.apps.core.security import create_access_token
from src.apps.db.models.research_execution_model import ResearchExecution
from src.apps.db.models.user_model import User
from src.apps.services.research import research_service
from src.research_assistant.orchestrator.research_orchestrator import (
    ResearchPlanResult,
    ResearchPlanningError,
)
from src.schemas.research_plan import ResearchPlan


def _valid_plan() -> ResearchPlan:
    return ResearchPlan.model_validate(
        {
            "topic": "Solar energy storage",
            "objective": "Compare current grid-scale solar storage technologies.",
            "research_questions": [
                {
                    "question_id": "q1",
                    "question": "Which technologies are used at grid scale?",
                    "objective": "Identify technologies and deployment characteristics.",
                },
                {
                    "question_id": "q2",
                    "question": "How do storage technologies compare?",
                    "objective": "Compare duration, cost, and maturity.",
                },
            ],
            "subtopics": [
                {
                    "title": "Technology comparison",
                    "description": "Compare the major grid-scale storage approaches.",
                    "related_questions": ["q1", "q2"],
                }
            ],
            "search_queries": [
                "grid scale solar storage technologies",
                "grid battery storage duration cost comparison",
            ],
            "research_methodology": "Compare primary technical reports and recent reviews.",
            "expected_outcomes": ["A comparative technology overview"],
        }
    )


class SuccessfulOrchestrator:
    async def create_plan(self, **kwargs) -> ResearchPlanResult:
        return ResearchPlanResult(
            plan=_valid_plan(),
            provider="gemini",
            model="gemini/test",
            duration_ms=12,
        )


def _auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(str(user.id))}"}


async def test_create_and_execute_research_task(
    client: AsyncClient, test_user: User, db_session, monkeypatch
) -> None:
    monkeypatch.setattr(
        research_service, "ResearchOrchestrator", SuccessfulOrchestrator
    )
    headers = _auth_headers(test_user)
    response = await client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "title": "Solar energy storage",
            "research_query": "Compare current grid-scale solar storage technologies",
            "research_depth": "standard",
            "output_format": "detailed_report",
        },
    )

    assert response.status_code == 201, response.text
    task = response.json()
    assert task["status"] == "pending"

    execution_response = await client.post(
        f"/api/v1/research/tasks/{task['id']}/execute",
        headers=headers,
    )
    assert execution_response.status_code == 200, execution_response.text
    execution = execution_response.json()
    assert execution["execution_id"] == execution["id"]
    assert execution["task_id"] == task["id"]
    assert execution["status"] == "completed"
    assert execution["created_at"]
    assert execution["updated_at"]
    assert execution["generated_plan"]["topic"] == "Solar energy storage"
    assert execution["generated_plan"]["search_queries"]
    assert execution["provider_name"] == "gemini"
    assert execution["model_name"] == "gemini/test"
    assert execution["planner_duration_ms"] == 12

    history_response = await client.get(
        f"/api/v1/research/tasks/{task['id']}/executions",
        headers=headers,
    )
    assert history_response.status_code == 200
    assert history_response.json()["total"] == 1

    sources_response = await client.get(
        f"/api/v1/research/tasks/{task['id']}/sources",
        headers=headers,
    )
    assert sources_response.status_code == 200
    assert sources_response.json() == []

    report_response = await client.get(
        f"/api/v1/research/tasks/{task['id']}/report",
        headers=headers,
    )
    assert report_response.status_code == 404

    # A completed execution is no longer active, so a new run is allowed.
    duplicate_response = await client.post(
        f"/api/v1/research/tasks/{task['id']}/execute",
        headers=headers,
    )
    assert duplicate_response.status_code == 200

    # An already active execution still prevents a duplicate run.
    db_session.add(ResearchExecution(task_id=UUID(task["id"]), status="queued"))
    await db_session.commit()
    active_duplicate = await client.post(
        f"/api/v1/research/tasks/{task['id']}/execute",
        headers=headers,
    )
    assert active_duplicate.status_code == 409


async def test_planner_failure_marks_execution_failed_without_leaking_details(
    client: AsyncClient, test_user: User, monkeypatch
) -> None:
    class FailingOrchestrator:
        async def create_plan(self, **kwargs):
            raise ResearchPlanningError("provider", "sanitized planner failure")

    monkeypatch.setattr(
        research_service,
        "ResearchOrchestrator",
        FailingOrchestrator,
    )
    headers = _auth_headers(test_user)
    task_response = await client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "title": "Planner failure case",
            "research_query": "Verify safe planner failure handling",
        },
    )
    task_id = task_response.json()["id"]

    response = await client.post(
        f"/api/v1/research/tasks/{task_id}/execute",
        headers=headers,
    )
    assert response.status_code == 502
    assert response.json()["detail"] == "Research planner could not produce a valid plan"

    history = await client.get(
        f"/api/v1/research/tasks/{task_id}/executions",
        headers=headers,
    )
    execution = history.json()["items"][0]
    assert execution["status"] == "failed"
    assert execution["error_message"] == "Research planning failed (provider)."
    assert "sanitized planner failure" not in execution["error_message"]


async def test_research_task_get_list_update_delete_calls(
    client: AsyncClient, test_user: User
) -> None:
    headers = _auth_headers(test_user)
    created = await client.post(
        "/api/v1/research/tasks",
        headers=headers,
        json={
            "title": "Task CRUD",
            "research_query": "Exercise the task service functions",
        },
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]

    listed = await client.get("/api/v1/research/tasks", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    retrieved = await client.get(f"/api/v1/research/tasks/{task_id}", headers=headers)
    assert retrieved.status_code == 200

    updated = await client.patch(
        f"/api/v1/research/tasks/{task_id}",
        headers=headers,
        json={"title": "Updated task title"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated task title"

    deleted = await client.delete(f"/api/v1/research/tasks/{task_id}", headers=headers)
    assert deleted.status_code == 204
    missing = await client.get(f"/api/v1/research/tasks/{task_id}", headers=headers)
    assert missing.status_code == 404


async def test_research_task_is_scoped_to_authenticated_user(
    client: AsyncClient, test_user: User, db_session
) -> None:
    response = await client.post(
        "/api/v1/research/tasks",
        headers=_auth_headers(test_user),
        json={
            "title": "Private task",
            "research_query": "This task belongs to the first user",
        },
    )
    assert response.status_code == 201, response.text

    another_user = User(
        full_name="Another User",
        email="another@example.com",
        password_hash="unused-test-hash",
        is_active=True,
    )
    db_session.add(another_user)
    await db_session.commit()
    await db_session.refresh(another_user)

    result = await client.get(
        f"/api/v1/research/tasks/{response.json()['id']}",
        headers=_auth_headers(another_user),
    )
    assert result.status_code == 404

    execution_result = await client.post(
        f"/api/v1/research/tasks/{response.json()['id']}/execute",
        headers=_auth_headers(another_user),
    )
    assert execution_result.status_code == 404
