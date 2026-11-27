"""Persist planner output and execution lifecycle timestamps.

Revision ID: b4e1c6d2f903
Revises: d2a04f73c891
Create Date: 2026-11-23
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b4e1c6d2f903"
down_revision: Union[str, Sequence[str], None] = "d2a04f73c891"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "research_executions",
        sa.Column("generated_plan", sa.JSON(), nullable=True),
        schema="public",
    )
    op.add_column(
        "research_executions",
        sa.Column("provider_name", sa.String(length=50), nullable=True),
        schema="public",
    )
    op.add_column(
        "research_executions",
        sa.Column("model_name", sa.String(length=150), nullable=True),
        schema="public",
    )
    op.add_column(
        "research_executions",
        sa.Column("planner_duration_ms", sa.Integer(), nullable=True),
        schema="public",
    )
    op.add_column(
        "research_executions",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        schema="public",
    )
    op.execute(
        sa.text(
            "UPDATE public.research_executions "
            "SET updated_at = created_at WHERE updated_at IS NULL"
        )
    )
    op.alter_column(
        "research_executions",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
        schema="public",
    )


def downgrade() -> None:
    raise NotImplementedError(
        "This migration is forward-only; retain persisted planner results."
    )
