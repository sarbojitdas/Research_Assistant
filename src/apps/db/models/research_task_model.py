import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    String,
    Text,
    DateTime,
    ForeignKey,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Change this import to match the Base used by your existing models.
from src.apps.db.base import Base


def utc_now():
    return datetime.now(timezone.utc)


class ResearchTask(Base):
    __tablename__ = "research_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    research_query: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    research_depth: Mapped[str] = mapped_column(
        String(30),
        default="standard",
        nullable=False,
    )

    output_format: Mapped[str] = mapped_column(
        String(50),
        default="detailed_report",
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    executions = relationship(
        "ResearchExecution",
        back_populates="task",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    sources = relationship(
        "ResearchSource",
        back_populates="task",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )