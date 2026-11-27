from sqlalchemy.ext.asyncio import AsyncEngine

from src.apps.api import main as api_main
from src.apps.core import database


async def test_application_lifespan_checks_and_disposes_database(
    monkeypatch, test_engine: AsyncEngine
) -> None:
    monkeypatch.setattr(database, "_engine", test_engine)
    monkeypatch.setattr(database, "_async_session_local", None)

    app = api_main.create_app()
    async with app.router.lifespan_context(app):
        assert database._engine is test_engine

    assert database._engine is None
