import importlib

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic.migration import MigrationContext
from alembic.operations import Operations

from src.apps.db import models as registered_models
from src.apps.db.base import Base


def test_auth_migration_is_safe_when_applied_to_existing_schema_twice(monkeypatch) -> None:
    migration = importlib.import_module("migrations.versions.c18d2a4f6e90_stabilize_auth_schema")
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "CREATE TABLE users "
                "(id CHAR(32) PRIMARY KEY NOT NULL, email VARCHAR(255) NOT NULL)"
            )
        )
        # SQLite does not implement ALTER COLUMN; PostgreSQL applies these defaults.
        monkeypatch.setattr(migration.op, "alter_column", lambda *args, **kwargs: None)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        inspector = sa.inspect(connection)
        user_columns = [column["name"] for column in inspector.get_columns("users")]
        assert user_columns.count("is_active") == 1
        assert user_columns.count("failed_login_attempts") == 1
        assert user_columns.count("locked_until") == 1
        assert inspector.get_table_names().count("refresh_tokens") == 1
        assert {index["name"] for index in inspector.get_indexes("refresh_tokens")} == {
            "ix_refresh_tokens_jti",
            "ix_refresh_tokens_user_id",
        }
    engine.dispose()


def test_auth_migration_creates_missing_app_tables_without_duplicates(monkeypatch) -> None:
    migration = importlib.import_module("migrations.versions.c18d2a4f6e90_stabilize_auth_schema")
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        monkeypatch.setattr(migration.op, "alter_column", lambda *args, **kwargs: None)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()

        inspector = sa.inspect(connection)
        assert {"users", "password_reset_otps", "refresh_tokens"}.issubset(
            set(inspector.get_table_names())
        )
        assert {column["name"] for column in inspector.get_columns("users")} == {
            "id", "full_name", "email", "password_hash", "is_active",
            "failed_login_attempts", "locked_until", "created_at", "updated_at",
        }
        assert len(inspector.get_indexes("refresh_tokens")) == 2
        assert len(inspector.get_indexes("password_reset_otps")) == 1
    engine.dispose()


def _research_migration():
    return importlib.import_module("migrations.versions.d2a04f73c891_add_research_tables")


def test_planner_migration_preserves_existing_rows_and_adds_plan_metadata(
    monkeypatch,
) -> None:
    migration = importlib.import_module(
        "migrations.versions.b4e1c6d2f903_persist_research_plans"
    )
    assert migration.down_revision == "d2a04f73c891"

    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        _run_research_upgrade(connection, _research_migration())
        connection.exec_driver_sql(
            "INSERT INTO public.research_executions "
            "(id, task_id, status, created_at) "
            "VALUES ('existing', 'task-id', 'queued', '2026-01-01 00:00:00')"
        )
        monkeypatch.setattr(migration.op, "alter_column", lambda *args, **kwargs: None)
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        columns = {
            column["name"]
            for column in sa.inspect(connection).get_columns(
                "research_executions", schema="public"
            )
        }
        assert {
            "generated_plan",
            "provider_name",
            "model_name",
            "planner_duration_ms",
            "updated_at",
        }.issubset(columns)
        row = connection.execute(
            sa.text(
                "SELECT id, status, generated_plan, updated_at "
                "FROM public.research_executions"
            )
        ).one()
        assert row.id == "existing"
        assert row.status == "queued"
        assert row.generated_plan is None
        assert row.updated_at == "2026-01-01 00:00:00"
    engine.dispose()


def _public_connection(engine: sa.Engine):
    connection = engine.connect()
    connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS public")
    connection.exec_driver_sql(
        "CREATE TABLE public.users (id CHAR(32) PRIMARY KEY NOT NULL)"
    )
    return connection


def _run_research_upgrade(connection, migration) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()


def test_research_migration_creates_public_tables_and_is_idempotent() -> None:
    migration = _research_migration()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        _run_research_upgrade(connection, migration)
        _run_research_upgrade(connection, migration)

        inspector = sa.inspect(connection)
        tables = set(inspector.get_table_names(schema="public"))
        expected_tables = set(migration.RESEARCH_TABLES)
        assert expected_tables.issubset(tables)

        expected_foreign_key_counts = {
            "research_tasks": 1,
            "research_executions": 1,
            "research_sources": 2,
            "research_reports": 1,
        }
        expected_indexes = {
            "research_tasks": {"ix_research_tasks_user_id", "ix_research_tasks_status"},
            "research_executions": {
                "ix_research_executions_task_id",
                "ix_research_executions_status",
            },
            "research_sources": {
                "ix_research_sources_task_id",
                "ix_research_sources_execution_id",
            },
            "research_reports": set(),
        }

        for table_name in migration.RESEARCH_TABLES:
            columns = {
                column["name"]: column
                for column in inspector.get_columns(table_name, schema="public")
            }
            assert set(columns) == set(migration._columns()[table_name])
            assert [
                name
                for name, column in columns.items()
                if not column["nullable"]
            ] == [
                name
                for name, (_, nullable) in migration._columns()[table_name].items()
                if not nullable
            ]
            assert inspector.get_pk_constraint(
                table_name, schema="public"
            )["constrained_columns"] == ["id"]
            foreign_keys = inspector.get_foreign_keys(table_name, schema="public")
            assert len(foreign_keys) == expected_foreign_key_counts[table_name]
            assert all(
                (foreign_key.get("options") or {}).get("ondelete") == "CASCADE"
                for foreign_key in foreign_keys
            )
            actual_indexes = {
                index["name"]
                for index in inspector.get_indexes(table_name, schema="public")
                if not index.get("duplicates_constraint")
            }
            assert actual_indexes == expected_indexes[table_name]

        report_uniques = inspector.get_unique_constraints(
            "research_reports", schema="public"
        )
        assert [constraint["column_names"] for constraint in report_uniques] == [
            ["execution_id"]
        ]
    engine.dispose()


def test_research_migration_schema_matches_orm_models() -> None:
    migration = _research_migration()
    postgres_dialect = postgresql.dialect()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        _run_research_upgrade(connection, migration)
        inspector = sa.inspect(connection)

        for table_name in migration.RESEARCH_TABLES:
            model_table = Base.metadata.tables[table_name]
            migration_columns = migration._columns()[table_name]
            model_columns = set(model_table.columns.keys())
            if table_name == "research_executions":
                model_columns.difference_update(
                    {
                        "generated_plan",
                        "provider_name",
                        "model_name",
                        "planner_duration_ms",
                        "updated_at",
                    }
                )
            assert model_columns == set(migration_columns)

            for column_name in migration_columns:
                model_column = model_table.columns[column_name]
                migration_type, migration_nullable = migration_columns[column_name]
                assert model_column.type.compile(dialect=postgres_dialect) == migration_type.compile(
                    dialect=postgres_dialect
                )
                assert model_column.nullable is migration_nullable
                assert model_column.server_default is None

            model_indexes = {
                index.name: (
                    tuple(column.name for column in index.columns),
                    index.unique,
                )
                for index in model_table.indexes
            }
            assert model_indexes == migration._indexes()[table_name]

            model_foreign_keys = {
                (
                    (foreign_key.parent.name,),
                    foreign_key.column.table.schema or migration.SCHEMA,
                    foreign_key.column.table.name,
                    (foreign_key.column.name,),
                    (foreign_key.ondelete or "").upper(),
                )
                for foreign_key in model_table.foreign_keys
            }
            assert model_foreign_keys == migration._foreign_keys()[table_name]

            expected_unique_columns = {
                tuple(column.name for column in constraint.columns)
                for constraint in model_table.constraints
                if isinstance(constraint, sa.UniqueConstraint)
            }
            actual_unique_columns = {
                tuple(constraint["column_names"])
                for constraint in inspector.get_unique_constraints(
                    table_name, schema=migration.SCHEMA
                )
            }
            assert actual_unique_columns == expected_unique_columns
    engine.dispose()


def test_research_migration_ignores_same_name_in_other_schema() -> None:
    migration = _research_migration()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        connection.exec_driver_sql(
            "CREATE TABLE research_tasks (id VARCHAR(10) PRIMARY KEY)"
        )
        _run_research_upgrade(connection, migration)
        inspector = sa.inspect(connection)
        assert set(inspector.get_table_names(schema="public")) >= set(
            migration.RESEARCH_TABLES
        )
        assert inspector.get_columns("research_tasks")[0]["type"].length == 10
        assert inspector.get_columns("research_tasks", schema="public")[0]["type"].length == 32
    engine.dispose()


def test_research_migration_rejects_incomplete_existing_table_before_ddl() -> None:
    migration = _research_migration()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        connection.exec_driver_sql(
            "CREATE TABLE public.research_tasks (id CHAR(32) PRIMARY KEY NOT NULL)"
        )
        with pytest.raises(RuntimeError, match=r"public\.research_tasks\.user_id is missing"):
            _run_research_upgrade(connection, migration)

        assert set(sa.inspect(connection).get_table_names(schema="public")) == {
            "users",
            "research_tasks",
        }
    engine.dispose()


def _create_existing_research_task_table(connection, *, cascade: bool, wrong_index: bool) -> None:
    delete_rule = " ON DELETE CASCADE" if cascade else ""
    connection.exec_driver_sql(
        """
        CREATE TABLE public.research_tasks (
            id CHAR(32) PRIMARY KEY NOT NULL,
            user_id CHAR(32) NOT NULL,
            title VARCHAR(255) NOT NULL,
            research_query TEXT NOT NULL,
            research_depth VARCHAR(30) NOT NULL,
            output_format VARCHAR(50) NOT NULL,
            status VARCHAR(30) NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
        """.replace("REFERENCES users(id)", f"REFERENCES users(id){delete_rule}")
    )
    user_index_column = "title" if wrong_index else "user_id"
    connection.exec_driver_sql(
        f"CREATE INDEX public.ix_research_tasks_user_id "
        f"ON research_tasks ({user_index_column})"
    )
    connection.exec_driver_sql(
        "CREATE INDEX public.ix_research_tasks_status ON research_tasks (status)"
    )


def test_research_migration_rejects_existing_foreign_key_without_cascade() -> None:
    migration = _research_migration()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        _create_existing_research_task_table(connection, cascade=False, wrong_index=False)
        with pytest.raises(RuntimeError, match="foreign keys"):
            _run_research_upgrade(connection, migration)
        assert set(sa.inspect(connection).get_table_names(schema="public")) == {
            "users",
            "research_tasks",
        }
    engine.dispose()


def test_research_migration_rejects_existing_index_with_wrong_columns() -> None:
    migration = _research_migration()
    engine = sa.create_engine("sqlite:///:memory:")
    with _public_connection(engine) as connection:
        _create_existing_research_task_table(connection, cascade=True, wrong_index=True)
        with pytest.raises(RuntimeError, match="ix_research_tasks_user_id"):
            _run_research_upgrade(connection, migration)
        assert set(sa.inspect(connection).get_table_names(schema="public")) == {
            "users",
            "research_tasks",
        }
    engine.dispose()
