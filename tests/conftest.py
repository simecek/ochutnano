import datetime as dt
from io import BytesIO
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session, delete

from app import auth
from app.config import settings
from app.db import get_engine
from app.main import app
from app.models import Cooked, Photo, Recipe
from app.photos import shrink

# The tests delete everything, so they never touch the database from .env.
SERVER = "postgresql://ochutnano:ochutnano@localhost:5433"


@pytest.fixture(scope="session")
def database():
    with psycopg.connect(f"{SERVER}/postgres", autocommit=True) as connection:
        connection.execute("DROP DATABASE IF EXISTS ochutnano_test WITH (FORCE)")
        connection.execute("CREATE DATABASE ochutnano_test")
    return f"{SERVER}/ochutnano_test"


@pytest.fixture(autouse=True)
def config(database, monkeypatch):
    get_engine.cache_clear()
    monkeypatch.setattr(settings, "database_url", database)
    monkeypatch.setattr(settings, "app_password", "owner-password")
    monkeypatch.setattr(settings, "friend_password", "friend-password")
    monkeypatch.setattr(settings, "good_friend_password", "good-friend-password")
    monkeypatch.setattr(settings, "session_secret", "test-secret")
    monkeypatch.setattr(settings, "api_key", "test-key")
    monkeypatch.setattr(settings, "fastapi_public_url", "https://ochutnano.test")
    auth._failures.clear()


@pytest.fixture
def client():
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        client.headers["Sec-Fetch-Site"] = "same-origin"  # like a browser on our own page
        yield client


@pytest.fixture
def login(client):
    def do(who: str):
        client.cookies.clear()
        response = client.post("/prihlaseni", data={"password": f"{who}-password"})
        assert response.status_code == 303
        return client

    return do


def jpeg(width: int = 2000, height: int = 1000) -> bytes:
    image = BytesIO()
    Image.new("RGB", (width, height), "orange").save(image, "JPEG")
    return image.getvalue()


@pytest.fixture
def data(client):
    """One public and one private recipe, each with a photo."""
    large, thumb = shrink(jpeg())
    with Session(get_engine()) as session:
        for model in (Cooked, Photo, Recipe):
            session.exec(delete(model))
        public = Recipe(slug="gulas", title="Guláš", note="víc papriky", tags=["maso"])
        secret = Recipe(slug="tajny", title="Tajný recept", private=True)
        session.add_all([public, secret])
        session.flush()
        photos = [Photo(recipe_id=r.id, large=large, thumb=thumb) for r in (public, secret)]
        session.add_all([*photos, Cooked(recipe_id=public.id, date=dt.date(2026, 12, 5))])
        session.commit()
        return SimpleNamespace(public_photo=photos[0].id, private_photo=photos[1].id)
