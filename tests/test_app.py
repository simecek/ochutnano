import pytest
from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.main import app


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_database_url_always_uses_psycopg(scheme):
    url = Settings(database_url=f"{scheme}://u:p@host/db?sslmode=require").sqlalchemy_url
    assert url == "postgresql+psycopg://u:p@host/db?sslmode=require"


def test_starts_without_database(monkeypatch):
    monkeypatch.setattr(settings, "database_url", "")
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "databáze zatím není připojená" in page.text
        assert client.get("/health").status_code == 503


def test_works_with_database():
    if not settings.database_url:
        pytest.skip("DATABASE_URL is not set")
    with TestClient(app) as client:
        assert "Databáze funguje" in client.get("/").text
        assert client.get("/health").json() == {"app": "ok", "database": "ok"}


def test_crawlers_are_blocked():
    assert "Disallow: /" in TestClient(app).get("/robots.txt").text
