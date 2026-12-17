from django.test import AsyncClient


async def test_healthz_returns_ok() -> None:
    """Liveness must not touch the database."""
    response = await AsyncClient().get("/api/v1/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
