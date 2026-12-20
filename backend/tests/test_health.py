import httpx
import pytest

from app.health import get_health
from app.main import app


def test_health_status():
    assert get_health().status == "ok"


@pytest.mark.anyio
async def test_health_endpoint():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {
        "status": "ok",
        "service": "semsiye-academy",
        "version": "0.1.0",
    }
