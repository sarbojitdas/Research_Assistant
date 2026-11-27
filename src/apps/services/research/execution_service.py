import asyncio
from uuid import UUID
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.services.research.research_service import plan_research_task
from src.research_assistant.orchestrator.research_orchestrator import (
    ResearchOrchestrator,
    ResearchPlanningError,
)
from src.apps.db.models.research_task_model import ResearchTask
from src.apps.db.models.research_execution_model import ResearchExecution


ACTIVE_EXECUTION_STATUSES = ("queued", "running")


async def create_research_execution(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
) -> ResearchExecution | None:

    try:
        # Lock the task row to prevent simultaneous execution requests
        # from creating multiple active executions.
        query = (
            select(ResearchTask)
            .where(
                ResearchTask.id == task_id,
                ResearchTask.user_id == user_id,
            )
            .with_for_update()
        )

        result = await db.execute(query)
        task = result.scalar_one_or_none()

        if task is None:
            return None

        active_query = select(ResearchExecution.id).where(
            ResearchExecution.task_id == task_id,
            ResearchExecution.status.in_(ACTIVE_EXECUTION_STATUSES),
        )

        active_result = await db.execute(active_query)

        if active_result.scalar_one_or_none() is not None:
            raise ValueError("This research task already has an active execution")

        execution = ResearchExecution(
            task_id=task.id,
            status="queued",
        )

        task.status = "queued"

        db.add(execution)

        await db.commit()
        await db.refresh(execution)

        return execution

    except Exception:
        await db.rollback()
        raise


async def execute_research_execution(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    execution_id: UUID,
    *,
    orchestrator: ResearchOrchestrator | None = None,
) -> ResearchExecution | None:
    """Run planner synchronously and persist the plan and lifecycle state.

    The execution and task are always selected through the owning user, so a
    caller cannot run or retrieve another user's execution by guessing IDs.
    """
    try:
        owned = await _load_owned_execution(
            db, user_id=user_id, task_id=task_id, execution_id=execution_id
        )
        if owned is None:
            return None
        task, execution = owned
        if execution.status != "queued":
            raise ValueError("This research execution is no longer queued")

        execution.status = "running"
        execution.started_at = datetime.now(timezone.utc)
        execution.error_message = None
        task.status = "running"
        await db.commit()

        plan_result = await plan_research_task(
            db=db,
            user_id=user_id,
            task_id=task_id,
            orchestrator=orchestrator,
        )
        if plan_result is None:
            raise LookupError("Research task is no longer available")

        owned = await _load_owned_execution(
            db, user_id=user_id, task_id=task_id, execution_id=execution_id
        )
        if owned is None:
            return None
        task, execution = owned
        # A concurrent cancellation must not be overwritten by planner success.
        if execution.status != "running":
            await db.commit()
            return execution

        execution.generated_plan = plan_result.plan.model_dump(mode="json")
        execution.provider_name = plan_result.provider
        execution.model_name = plan_result.model
        execution.planner_duration_ms = plan_result.duration_ms
        execution.status = "completed"
        execution.completed_at = datetime.now(timezone.utc)
        task.status = "completed"
        await db.commit()
        await db.refresh(execution)
        return execution
    except asyncio.CancelledError:
        await db.rollback()
        await _mark_execution_failed(
            db=db,
            user_id=user_id,
            task_id=task_id,
            execution_id=execution_id,
            error_message="Research planning was interrupted.",
        )
        raise
    except Exception as exc:
        await db.rollback()
        await _mark_execution_failed(
            db=db,
            user_id=user_id,
            task_id=task_id,
            execution_id=execution_id,
            error_message=_safe_execution_error(exc),
        )
        if isinstance(exc, LookupError):
            return None
        raise


async def _load_owned_execution(
    db: AsyncSession,
    *,
    user_id: UUID,
    task_id: UUID,
    execution_id: UUID,
) -> tuple[ResearchTask, ResearchExecution] | None:
    """Load and lock task then execution, matching cancellation lock order."""
    task_result = await db.execute(
        select(ResearchTask)
        .where(ResearchTask.id == task_id, ResearchTask.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    task = task_result.scalar_one_or_none()
    if task is None:
        return None

    execution_result = await db.execute(
        select(ResearchExecution)
        .where(
            ResearchExecution.id == execution_id,
            ResearchExecution.task_id == task_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    execution = execution_result.scalar_one_or_none()
    if execution is None:
        return None
    return task, execution


async def _mark_execution_failed(
    *,
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    execution_id: UUID,
    error_message: str,
) -> None:
    """Best-effort terminal failure update without exposing provider details."""
    try:
        owned = await _load_owned_execution(
            db, user_id=user_id, task_id=task_id, execution_id=execution_id
        )
        if owned is None:
            return
        task, execution = owned
        if execution.status != "running":
            return
        now = datetime.now(timezone.utc)
        execution.status = "failed"
        execution.error_message = error_message
        execution.completed_at = now
        task.status = "failed"
        await db.commit()
    except Exception:
        await db.rollback()


def _safe_execution_error(exc: Exception) -> str:
    if isinstance(exc, ResearchPlanningError):
        return f"Research planning failed ({exc.category})."
    if isinstance(exc, LookupError):
        return "Research task is no longer available."
    return "Research planning failed due to an internal error."


async def get_task_executions(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
):
    # Join through ResearchTask to enforce ownership.
    query = (
        select(ResearchExecution)
        .join(
            ResearchTask,
            ResearchExecution.task_id == ResearchTask.id,
        )
        .where(
            ResearchTask.id == task_id,
            ResearchTask.user_id == user_id,
        )
        .order_by(ResearchExecution.created_at.desc())
    )

    result = await db.execute(query)
    return result.scalars().all()


async def get_task_sources(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
):
    from src.apps.db.models.research_source_model import ResearchSource

    query = (
        select(ResearchSource)
        .join(
            ResearchTask,
            ResearchSource.task_id == ResearchTask.id,
        )
        .where(
            ResearchTask.id == task_id,
            ResearchTask.user_id == user_id,
        )
        .order_by(ResearchSource.created_at.desc())
    )

    result = await db.execute(query)
    return result.scalars().all()


async def get_latest_task_report(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
):
    from src.apps.db.models.research_report_model import ResearchReport

    query = (
        select(ResearchReport)
        .join(
            ResearchExecution,
            ResearchReport.execution_id == ResearchExecution.id,
        )
        .join(
            ResearchTask,
            ResearchExecution.task_id == ResearchTask.id,
        )
        .where(
            ResearchTask.id == task_id,
            ResearchTask.user_id == user_id,
        )
        .order_by(ResearchExecution.created_at.desc())
        .limit(1)
    )

    result = await db.execute(query)
    return result.scalar_one_or_none()



async def cancel_research_execution(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    execution_id: UUID,
) -> ResearchExecution | None:
    """
    Cancel a queued or running execution belonging to the authenticated user.

    Returns None if the task or execution does not belong to the user
    or does not exist.
    """

    try:
        # Lock the task first to serialize execution operations for this task.
        task_query = (
            select(ResearchTask)
            .where(
                ResearchTask.id == task_id,
                ResearchTask.user_id == user_id,
            )
            .with_for_update()
        )

        task_result = await db.execute(task_query)
        task = task_result.scalar_one_or_none()

        if task is None:
            return None

        # Find and lock the execution under this task.
        execution_query = (
            select(ResearchExecution)
            .where(
                ResearchExecution.id == execution_id,
                ResearchExecution.task_id == task_id,
            )
            .with_for_update()
        )

        execution_result = await db.execute(execution_query)
        execution = execution_result.scalar_one_or_none()

        if execution is None:
            return None

        if execution.status not in ("queued", "running"):
            raise ValueError(
                f"Cannot cancel an execution with status '{execution.status}'"
            )

        now = datetime.now(timezone.utc)

        execution.status = "cancelled"
        execution.completed_at = now

        task.status = "cancelled"

        await db.commit()
        await db.refresh(execution)

        return execution

    except Exception:
        await db.rollback()
        raise
