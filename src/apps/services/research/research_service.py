"""Application-level planning for a user-owned research task."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.services.research.task_service import get_research_task
from src.research_assistant.orchestrator.research_orchestrator import (
    ResearchOrchestrator,
    ResearchPlanResult,
)


async def plan_research_task(
    *,
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    orchestrator: ResearchOrchestrator | None = None,
) -> ResearchPlanResult | None:
    """Return a validated planner result for an owned task.

    Returns ``None`` when the task does not belong to the requested user or
    does not exist. The execution service owns persistence and lifecycle state.
    """
    task = await get_research_task(db=db, user_id=user_id, task_id=task_id)
    if task is None:
        return None

    selected_orchestrator = orchestrator or ResearchOrchestrator()
    return await selected_orchestrator.create_plan(
        topic=task.title,
        objective=task.research_query,
        research_depth=task.research_depth,
    )
