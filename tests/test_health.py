import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import client  # noqa: F401
from src.apps.api.main import create_app
from src.apps.core.config import settings


class TestHealth:
    async def test_health_check(self, client: AsyncClient) -> None:
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "Autonomous Research Assistant"

    async def test_openapi_docs(self, client: AsyncClient) -> None:
        response = await client.get("/openapi.json")
        assert response.status_code == 200

    async def test_docs_endpoint(self, client: AsyncClient) -> None:
        response = await client.get("/docs")
        assert response.status_code == 200

    async def test_cors_allows_only_configured_origin(self, monkeypatch) -> None:
        monkeypatch.setattr(settings, "CORS_ORIGINS", "https://trusted.example")
        app = create_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as test_client:
            allowed = await test_client.get(
                "/health", headers={"Origin": "https://trusted.example"}
            )
            denied = await test_client.get(
                "/health", headers={"Origin": "https://untrusted.example"}
            )

        assert allowed.headers["access-control-allow-origin"] == "https://trusted.example"
        assert "access-control-allow-origin" not in denied.headers
