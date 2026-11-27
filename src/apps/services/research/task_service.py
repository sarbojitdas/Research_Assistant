from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from src.apps.db.models.research_task_model import ResearchTask
from src.apps.db.schemas.task_schema import (
    ResearchTaskCreate,
    ResearchTaskUpdate,
)


async def create_research_task(
    db: AsyncSession,
    user_id: UUID,
    payload: ResearchTaskCreate,
) -> ResearchTask:

    task = ResearchTask(
        user_id=user_id,
        title=payload.title,
        research_query=payload.research_query,
        research_depth=payload.research_depth,
        output_format=payload.output_format,
        status="pending",
    )

    db.add(task)

    try:
        await db.commit()
        await db.refresh(task)
        return task
    except Exception:
        await db.rollback()
        raise


async def get_user_research_tasks(
    db: AsyncSession,
    user_id: UUID,
    page: int = 1,
    page_size: int = 10,
):
    offset = (page - 1) * page_size

    query = (
        select(ResearchTask)
        .where(ResearchTask.user_id == user_id)
        .order_by(ResearchTask.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )

    count_query = (
        select(func.count())
        .select_from(ResearchTask)
        .where(ResearchTask.user_id == user_id)
    )

    result = await db.execute(query)
    count_result = await db.execute(count_query)

    return result.scalars().all(), count_result.scalar_one()


async def get_research_task(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
) -> ResearchTask | None:

    query = select(ResearchTask).where(
        ResearchTask.id == task_id,
        ResearchTask.user_id == user_id,
    )

    result = await db.execute(query)
    return result.scalar_one_or_none()


async def update_research_task(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
    payload: ResearchTaskUpdate,
) -> ResearchTask | None:

    task = await get_research_task(db, user_id, task_id)

    if task is None:
        return None

    if task.status in ("queued", "running"):
        raise ValueError("A running research task cannot be updated")

    update_data = payload.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(task, field, value)

    try:
        await db.commit()
        await db.refresh(task)
        return task
    except Exception:
        await db.rollback()
        raise


async def delete_research_task(
    db: AsyncSession,
    user_id: UUID,
    task_id: UUID,
) -> bool:

    task = await get_research_task(db, user_id, task_id)

    if task is None:
        return False

    if task.status in ("queued", "running"):
        raise ValueError("A running research task cannot be deleted")

    try:
        await db.delete(task)
        await db.commit()
        return True
    except Exception:
        await db.rollback()
        raise