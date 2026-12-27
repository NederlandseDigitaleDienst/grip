import os

from fastapi.testclient import TestClient

from grip.app import create_app
from grip.settings import Settings


def check(database_url: str) -> tuple[int, dict[str, object]]:
    response = TestClient(create_app(Settings(database_url=database_url))).get("/api/v1/gezondheid")
    body: dict[str, object] = response.json()
    return response.status_code, body


def test_healthy_with_a_database() -> None:
    assert check(os.environ["GRIP_DATABASE_URL"]) == (200, {"status": "goed"})


def test_unhealthy_without_a_database() -> None:
    assert check("postgresql://grip@127.0.0.1:1/grip") == (
        503,
        {"title": "Tijdelijk niet beschikbaar", "status": 503, "detail": "Grip kan niet bij de database."},
    )
