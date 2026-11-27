import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    String,
    Text,
    DateTime,
    ForeignKey,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.apps.db.base import Base


class ResearchExecution(Base):
    __tablename__ = "research_executions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("research_tasks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        nullable=False,
        index=True,
    )

    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Reserved for future LangGraph persistence/checkpointing.
    graph_thread_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    generated_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    provider_name: Mapped[str | None] = mapped_column(String(50), nullable=True)

    model_name: Mapped[str | None] = mapped_column(String(150), nullable=True)

    planner_duration_ms: Mapped[int | None] = mapped_column(nullable=True)

    task = relationship(
        "ResearchTask",
        back_populates="executions",
    )

    sources = relationship(
        "ResearchSource",
        back_populates="execution",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    report = relationship(
        "ResearchReport",
        back_populates="execution",
        cascade="all, delete-orphan",
        uselist=False,
        passive_deletes=True,
    )
