"""Create and validate the public research tables.

Revision ID: d2a04f73c891
Revises: c18d2a4f6e90
Create Date: 2026-11-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2a04f73c891"
down_revision: Union[str, Sequence[str], None] = "c18d2a4f6e90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "public"
RESEARCH_TABLES = (
    "research_tasks",
    "research_executions",
    "research_sources",
    "research_reports",
)


def _columns() -> dict[str, dict[str, tuple[sa.types.TypeEngine, bool]]]:
    """Types and nullability mirrored from the research ORM models."""
    uuid_type = sa.Uuid(as_uuid=True)
    timestamp_type = sa.DateTime(timezone=True)
    return {
        "research_tasks": {
            "id": (uuid_type, False),
            "user_id": (uuid_type, False),
            "title": (sa.String(255), False),
            "research_query": (sa.Text(), False),
            "research_depth": (sa.String(30), False),
            "output_format": (sa.String(50), False),
            "status": (sa.String(30), False),
            "created_at": (timestamp_type, False),
            "updated_at": (timestamp_type, False),
        },
        "research_executions": {
            "id": (uuid_type, False),
            "task_id": (uuid_type, False),
            "status": (sa.String(30), False),
            "started_at": (timestamp_type, True),
            "completed_at": (timestamp_type, True),
            "error_message": (sa.Text(), True),
            "graph_thread_id": (sa.String(255), True),
            "created_at": (timestamp_type, False),
        },
        "research_sources": {
            "id": (uuid_type, False),
            "task_id": (uuid_type, False),
            "execution_id": (uuid_type, False),
            "title": (sa.String(500), True),
            "url": (sa.Text(), False),
            "content": (sa.Text(), True),
            "source_type": (sa.String(50), False),
            "created_at": (timestamp_type, False),
        },
        "research_reports": {
            "id": (uuid_type, False),
            "execution_id": (uuid_type, False),
            "summary": (sa.Text(), True),
            "content": (sa.Text(), False),
            "format": (sa.String(50), False),
            "generated_at": (timestamp_type, False),
        },
    }


def _foreign_keys() -> dict[str, set[tuple[tuple[str, ...], str, str, tuple[str, ...], str]]]:
    return {
        "research_tasks": {
            (("user_id",), SCHEMA, "users", ("id",), "CASCADE"),
        },
        "research_executions": {
            (("task_id",), SCHEMA, "research_tasks", ("id",), "CASCADE"),
        },
        "research_sources": {
            (("task_id",), SCHEMA, "research_tasks", ("id",), "CASCADE"),
            (("execution_id",), SCHEMA, "research_executions", ("id",), "CASCADE"),
        },
        "research_reports": {
            (("execution_id",), SCHEMA, "research_executions", ("id",), "CASCADE"),
        },
    }


def _indexes() -> dict[str, dict[str, tuple[tuple[str, ...], bool]]]:
    return {
        "research_tasks": {
            "ix_research_tasks_user_id": (("user_id",), False),
            "ix_research_tasks_status": (("status",), False),
        },
        "research_executions": {
            "ix_research_executions_task_id": (("task_id",), False),
            "ix_research_executions_status": (("status",), False),
        },
        "research_sources": {
            "ix_research_sources_task_id": (("task_id",), False),
            "ix_research_sources_execution_id": (("execution_id",), False),
        },
        "research_reports": {},
    }


def _schema_error(message: str) -> RuntimeError:
    return RuntimeError(
        f"Research migration found an incompatible {SCHEMA} schema: {message}. "
        "Repair the existing schema manually without dropping data, then rerun "
        "this migration."
    )


def _type_name(type_: sa.types.TypeEngine, dialect: sa.engine.Dialect) -> str:
    return str(type_.compile(dialect=dialect)).strip().upper()


def _validate_users_table(inspector: sa.Inspector, dialect: sa.engine.Dialect) -> None:
    if "users" not in inspector.get_table_names(schema=SCHEMA):
        raise _schema_error(
            f"required parent table {SCHEMA}.users is missing; apply the parent auth migration first"
        )

    columns = {
        column["name"]: column
        for column in inspector.get_columns("users", schema=SCHEMA)
    }
    user_id = columns.get("id")
    if user_id is None:
        raise _schema_error(f"{SCHEMA}.users.id is missing")
    expected_uuid = sa.Uuid(as_uuid=True)
    if _type_name(user_id["type"], dialect) != _type_name(expected_uuid, dialect):
        raise _schema_error(
            f"{SCHEMA}.users.id must be UUID; found {user_id['type']}"
        )
    if user_id["nullable"]:
        raise _schema_error(f"{SCHEMA}.users.id must be NOT NULL")
    primary_key = inspector.get_pk_constraint("users", schema=SCHEMA)
    if tuple(primary_key.get("constrained_columns") or ()) != ("id",):
        raise _schema_error(f"{SCHEMA}.users must have primary key (id)")


def _validate_table(
    inspector: sa.Inspector,
    dialect: sa.engine.Dialect,
    table_name: str,
) -> None:
    expected_columns = _columns()[table_name]
    actual_columns = {
        column["name"]: column
        for column in inspector.get_columns(table_name, schema=SCHEMA)
    }

    for column_name, (expected_type, expected_nullable) in expected_columns.items():
        actual = actual_columns.get(column_name)
        if actual is None:
            raise _schema_error(f"{SCHEMA}.{table_name}.{column_name} is missing")
        if _type_name(actual["type"], dialect) != _type_name(expected_type, dialect):
            raise _schema_error(
                f"{SCHEMA}.{table_name}.{column_name} has type {actual['type']}; "
                f"expected {expected_type}"
            )
        if actual["nullable"] is not expected_nullable:
            expected_nullability = "NULL" if expected_nullable else "NOT NULL"
            raise _schema_error(
                f"{SCHEMA}.{table_name}.{column_name} must be {expected_nullability}"
            )
        if actual.get("default") is not None:
            raise _schema_error(
                f"{SCHEMA}.{table_name}.{column_name} has unexpected server default "
                f"{actual['default']!r}; the ORM model defines a Python-side default"
            )

    primary_key = inspector.get_pk_constraint(table_name, schema=SCHEMA)
    if tuple(primary_key.get("constrained_columns") or ()) != ("id",):
        raise _schema_error(f"{SCHEMA}.{table_name} must have primary key (id)")

    actual_foreign_keys = set()
    for foreign_key in inspector.get_foreign_keys(table_name, schema=SCHEMA):
        options = foreign_key.get("options") or {}
        actual_foreign_keys.add(
            (
                tuple(foreign_key.get("constrained_columns") or ()),
                foreign_key.get("referred_schema") or SCHEMA,
                foreign_key.get("referred_table"),
                tuple(foreign_key.get("referred_columns") or ()),
                str(options.get("ondelete", "")).upper(),
            )
        )
    expected_foreign_keys = _foreign_keys()[table_name]
    if actual_foreign_keys != expected_foreign_keys:
        raise _schema_error(
            f"{SCHEMA}.{table_name} foreign keys are {actual_foreign_keys!r}; "
            f"expected {expected_foreign_keys!r} with ON DELETE CASCADE"
        )

    expected_unique_constraints = (
        {("execution_id",)} if table_name == "research_reports" else set()
    )
    actual_unique_constraints = {
        tuple(constraint.get("column_names") or ())
        for constraint in inspector.get_unique_constraints(table_name, schema=SCHEMA)
    }
    if actual_unique_constraints != expected_unique_constraints:
        raise _schema_error(
            f"{SCHEMA}.{table_name} unique constraints are {actual_unique_constraints!r}; "
            f"expected {expected_unique_constraints!r}"
        )

    expected_indexes = _indexes()[table_name]
    actual_indexes = {}
    for index in inspector.get_indexes(table_name, schema=SCHEMA):
        if index.get("duplicates_constraint"):
            continue
        actual_indexes[index["name"]] = (
            tuple(index.get("column_names") or ()),
            bool(index.get("unique")),
        )
    actual_signatures = set(actual_indexes.values())
    for index_name, expected_definition in expected_indexes.items():
        actual_definition = actual_indexes.get(index_name)
        if actual_definition is not None and actual_definition != expected_definition:
            raise _schema_error(
                f"index {SCHEMA}.{index_name} is {actual_definition!r}; "
                f"expected columns/unique={expected_definition!r}"
            )
        if expected_definition not in actual_signatures:
            raise _schema_error(
                f"{SCHEMA}.{table_name} is missing an index on "
                f"columns/unique={expected_definition!r}"
            )

    unique_constraint_signatures = {
        tuple(constraint.get("column_names") or ())
        for constraint in inspector.get_unique_constraints(table_name, schema=SCHEMA)
    }
    for index_name, definition in actual_indexes.items():
        columns, unique = definition
        if unique and columns not in unique_constraint_signatures and definition not in expected_indexes.values():
            raise _schema_error(
                f"{SCHEMA}.{table_name} has unexpected unique index "
                f"{index_name} on {columns!r}"
            )


def _create_research_tables(missing_tables: set[str]) -> None:
    uuid_type = sa.Uuid(as_uuid=True)
    timestamp_type = sa.DateTime(timezone=True)

    if "research_tasks" in missing_tables:
        op.create_table(
            "research_tasks",
            sa.Column("id", uuid_type, nullable=False),
            sa.Column("user_id", uuid_type, nullable=False),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("research_query", sa.Text(), nullable=False),
            sa.Column("research_depth", sa.String(30), nullable=False),
            sa.Column("output_format", sa.String(50), nullable=False),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("created_at", timestamp_type, nullable=False),
            sa.Column("updated_at", timestamp_type, nullable=False),
            sa.ForeignKeyConstraint(
                ["user_id"], ["public.users.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            schema=SCHEMA,
        )
    if "research_executions" in missing_tables:
        op.create_table(
            "research_executions",
            sa.Column("id", uuid_type, nullable=False),
            sa.Column("task_id", uuid_type, nullable=False),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("started_at", timestamp_type, nullable=True),
            sa.Column("completed_at", timestamp_type, nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("graph_thread_id", sa.String(255), nullable=True),
            sa.Column("created_at", timestamp_type, nullable=False),
            sa.ForeignKeyConstraint(
                ["task_id"], ["public.research_tasks.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            schema=SCHEMA,
        )
    if "research_sources" in missing_tables:
        op.create_table(
            "research_sources",
            sa.Column("id", uuid_type, nullable=False),
            sa.Column("task_id", uuid_type, nullable=False),
            sa.Column("execution_id", uuid_type, nullable=False),
            sa.Column("title", sa.String(500), nullable=True),
            sa.Column("url", sa.Text(), nullable=False),
            sa.Column("content", sa.Text(), nullable=True),
            sa.Column("source_type", sa.String(50), nullable=False),
            sa.Column("created_at", timestamp_type, nullable=False),
            sa.ForeignKeyConstraint(
                ["task_id"], ["public.research_tasks.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["execution_id"],
                ["public.research_executions.id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            schema=SCHEMA,
        )
    if "research_reports" in missing_tables:
        op.create_table(
            "research_reports",
            sa.Column("id", uuid_type, nullable=False),
            sa.Column("execution_id", uuid_type, nullable=False),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("format", sa.String(50), nullable=False),
            sa.Column("generated_at", timestamp_type, nullable=False),
            sa.ForeignKeyConstraint(
                ["execution_id"],
                ["public.research_executions.id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("execution_id", name="uq_research_reports_execution_id"),
            schema=SCHEMA,
        )

    for table_name, indexes in _indexes().items():
        if table_name not in missing_tables:
            continue
        for index_name, (columns, unique) in indexes.items():
            op.create_index(
                index_name,
                table_name,
                list(columns),
                unique=unique,
                schema=SCHEMA,
            )


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if bind.dialect.name == "postgresql" and SCHEMA not in inspector.get_schema_names():
        raise _schema_error(f"schema {SCHEMA!r} does not exist")

    _validate_users_table(inspector, bind.dialect)
    existing_tables = set(inspector.get_table_names(schema=SCHEMA))

    # Validate every pre-existing research table before issuing any DDL. This
    # prevents a partial upgrade when a same-named table has a wrong shape.
    for table_name in RESEARCH_TABLES:
        if table_name in existing_tables:
            _validate_table(inspector, bind.dialect, table_name)

    missing_tables = {name for name in RESEARCH_TABLES if name not in existing_tables}
    if missing_tables:
        _create_research_tables(missing_tables)

    inspector = sa.inspect(bind)
    for table_name in RESEARCH_TABLES:
        _validate_table(inspector, bind.dialect, table_name)


def downgrade() -> None:
    """Forward-only: pre-existing compatible tables may be adopted by upgrade."""
    raise NotImplementedError(
        "This schema-validating migration is forward-only; use a reviewed, "
        "data-preserving follow-up migration if rollback is required."
    )
