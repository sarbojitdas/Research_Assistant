from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.core.database import get_db

# Reuse the exact current-user dependency from your auth module.

from src.apps.dependencies.auth import get_current_user
from src.apps.db.schemas.task_schema import (
    ResearchTaskCreate,
    ResearchTaskUpdate,
    ResearchTaskResponse,
    ResearchTaskListResponse,
)

from src.apps.db.schemas.execution_schema import (
    ResearchExecutionResponse,
    ResearchExecutionListResponse,
)

from src.apps.db.schemas.source_schema import (
    ResearchSourceResponse,
)

from src.apps.db.schemas.report_schema import (
    ResearchReportResponse,
)

from src.apps.services.research.task_service import create_research_task, get_user_research_tasks, get_research_task, update_research_task, delete_research_task
from src.apps.services.research.execution_service import create_research_execution, get_task_executions, get_task_sources, get_latest_task_report, cancel_research_execution
from src.apps.services.research.execution_service import execute_research_execution
from src.research_assistant.orchestrator.research_orchestrator import ResearchPlanningError


router = APIRouter(
    prefix="/research",
    tags=["Research Management"],
)


# ---------------------------------------------------------
# CREATE RESEARCH TASK
# ---------------------------------------------------------

@router.post(
    "/tasks",
    response_model=ResearchTaskResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_task(
    payload: ResearchTaskCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await create_research_task(
        db=db,
        user_id=current_user.id,
        payload=payload,
    )


# ---------------------------------------------------------
# LIST USER RESEARCH TASKS
# ---------------------------------------------------------

@router.get(
    "/tasks",
    response_model=ResearchTaskListResponse,
)
async def list_tasks(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    tasks, total = await get_user_research_tasks(
        db=db,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
    )

    return {
        "items": tasks,
        "page": page,
        "page_size": page_size,
        "total": total,
    }


# ---------------------------------------------------------
# GET RESEARCH TASK
# ---------------------------------------------------------

@router.get(
    "/tasks/{task_id}",
    response_model=ResearchTaskResponse,
)
async def get_task(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    task = await get_research_task(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    return task


# ---------------------------------------------------------
# UPDATE RESEARCH TASK
# ---------------------------------------------------------

@router.patch(
    "/tasks/{task_id}",
    response_model=ResearchTaskResponse,
)
async def update_task(
    task_id: UUID,
    payload: ResearchTaskUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        task = await update_research_task(
            db=db,
            user_id=current_user.id,
            task_id=task_id,
            payload=payload,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    return task


# ---------------------------------------------------------
# DELETE RESEARCH TASK
# ---------------------------------------------------------

@router.delete(
    "/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_task(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        deleted = await delete_research_task(
            db=db,
            user_id=current_user.id,
            task_id=task_id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    return None


# ---------------------------------------------------------
# START RESEARCH EXECUTION
# ---------------------------------------------------------

@router.post(
    "/tasks/{task_id}/execute",
    response_model=ResearchExecutionResponse,
    status_code=status.HTTP_200_OK,
)
async def execute_research(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        execution = await create_research_execution(
            db=db,
            user_id=current_user.id,
            task_id=task_id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )

    if execution is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    try:
        completed_execution = await execute_research_execution(
            db=db,
            user_id=current_user.id,
            task_id=task_id,
            execution_id=execution.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ResearchPlanningError as exc:
        if exc.category == "timeout":
            response_status = status.HTTP_504_GATEWAY_TIMEOUT
            detail = "Research planning timed out"
        elif exc.category in {"configuration", "authentication", "rate_limit"}:
            response_status = status.HTTP_503_SERVICE_UNAVAILABLE
            detail = "Research planner is temporarily unavailable"
        else:
            response_status = status.HTTP_502_BAD_GATEWAY
            detail = "Research planner could not produce a valid plan"
        raise HTTPException(status_code=response_status, detail=detail) from exc

    if completed_execution is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task or execution not found",
        )
    return completed_execution


# ---------------------------------------------------------
# GET EXECUTION HISTORY
# ---------------------------------------------------------

@router.get(
    "/tasks/{task_id}/executions",
    response_model=ResearchExecutionListResponse,
)
async def get_execution_history(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    executions = await get_task_executions(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    # Distinguish an empty execution history from a missing task.
    task = await get_research_task(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    return {
        "items": executions,
        "total": len(executions),
    }


# ---------------------------------------------------------
# GET RESEARCH SOURCES
# ---------------------------------------------------------

@router.get(
    "/tasks/{task_id}/sources",
    response_model=list[ResearchSourceResponse],
)
async def get_research_sources(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    task = await get_research_task(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    return await get_task_sources(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )


# ---------------------------------------------------------
# GET LATEST RESEARCH REPORT
# ---------------------------------------------------------

@router.get(
    "/tasks/{task_id}/report",
    response_model=ResearchReportResponse,
)
async def get_research_report(
    task_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    task = await get_research_task(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task not found",
        )

    report = await get_latest_task_report(
        db=db,
        user_id=current_user.id,
        task_id=task_id,
    )

    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research report not available",
        )

    return report

# ---------------------------------------------------------
# CANCEL RESEARCH EXECUTION
# ---------------------------------------------------------

@router.post(
    "/tasks/{task_id}/executions/{execution_id}/cancel",
    response_model=ResearchExecutionResponse,
    status_code=status.HTTP_200_OK,
)
async def cancel_execution(
    task_id: UUID,
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    try:
        execution = await cancel_research_execution(
            db=db,
            user_id=current_user.id,
            task_id=task_id,
            execution_id=execution_id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )

    if execution is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Research task or execution not found",
        )

    return execution
