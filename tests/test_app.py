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
        assert client.get("/prihlaseni").status_code == 200
        assert client.get("/health").status_code == 503


def test_health(client):
    assert client.get("/health").json() == {"app": "ok", "database": "ok"}


def test_crawlers_are_blocked(client):
    assert "Disallow: /" in client.get("/robots.txt").text


def test_recipe_page_shows_everything(login, data):
    page = login("owner").get("/recept/gulas").text
    for expected in ("Guláš", "víc papriky", "maso", "Naposledy 5. 12. 2026"):
        assert expected in page


def test_text_from_recipes_is_escaped(login, data):
    from sqlmodel import Session

    from app.db import get_engine
    from app.models import Recipe

    with Session(get_engine()) as session:
        session.add(
            Recipe(slug="zly", title="<script>x</script>", source_url="javascript:alert(1)")
        )
        session.commit()
    page = login("owner").get("/recept/zly").text
    assert "<script>" not in page
    assert "javascript:" not in page
