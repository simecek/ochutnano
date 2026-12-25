"""A backup is only good if the collection comes back from it."""

import io
import json
import zipfile

import pytest
from sqlmodel import Session, delete, select

from app import recipes
from app.auth import Role
from app.db import get_engine
from app.models import Cooked, Photo, Recipe


@pytest.fixture
def owner(login, data):
    return login("owner")


def snapshot() -> dict:
    """Everything worth keeping, without the internal numbers."""
    with Session(get_engine()) as session:
        return {
            r.slug: (
                r.model_dump(exclude={"id"}),
                recipes.cooked_dates(session, r),
                session.exec(select(Photo.large).where(Photo.recipe_id == r.id)).first(),
            )
            for r in recipes.list_recipes(session, Role.owner)
        }


def delete_everything():
    with Session(get_engine()) as session:
        for model in (Cooked, Photo, Recipe):
            session.exec(delete(model))
        session.commit()


def send(client, content: bytes):
    return client.post("/zaloha", files={"soubor": ("zaloha.zip", content)})


def test_delete_everything_and_get_it_back(owner):
    form = {
        "title": "Guláš",
        "tags": "maso",
        "time_minutes": "90",
        "servings": "4",
        "ingredients": "# Základ\n1 kg kližky",
        "steps": "# Vařte\nDvě hodiny.",
        "source_url": "https://example.com/gulas",
    }
    owner.post("/recept/gulas/upravit", data=form)
    owner.post("/recept/gulas/hodnoceni", data={"hodnoceni": 5})
    owner.post("/recept/gulas/ochutnano")
    before = snapshot()
    assert len(before["gulas"][1]) == 2 and before["gulas"][2] and before["tajny"][0]["private"]

    response = owner.get("/zaloha/stahnout")
    assert ".zip" in response.headers["content-disposition"]
    delete_everything()
    assert snapshot() == {}

    assert "Obnovené recepty: 2" in send(owner, response.content).text
    assert snapshot() == before


def test_backup_is_readable_without_the_app(owner):
    with zipfile.ZipFile(io.BytesIO(owner.get("/zaloha/stahnout").content)) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == {"recepty.json", "fotky/gulas.webp", "fotky/tajny.webp"}
        text = archive.read("recepty.json").decode()
    assert "víc papriky" in text


def test_restore_never_overwrites(owner):
    saved = owner.get("/zaloha/stahnout").content
    owner.post("/recept/gulas/poznamka", data={"poznamka": "novější"})
    owner.post("/recept/tajny/smazat")
    assert "Obnovené recepty: 1. Už ve sbírce byly: 1" in send(owner, saved).text
    assert snapshot()["gulas"][0]["note"] == "novější"
    assert snapshot()["tajny"][0]["private"], "a private recipe must come back as private"


def change(saved: bytes, edit) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(saved)) as old, zipfile.ZipFile(out, "w") as new:
        content = json.loads(old.read("recepty.json"))
        edit(content)
        new.writestr("recepty.json", json.dumps(content))
    return out.getvalue()


def test_one_damaged_recipe_does_not_stop_the_others(owner):
    saved = owner.get("/zaloha/stahnout").content
    delete_everything()

    def damage(content):
        content["recipes"][0]["rating"] = 99

    page = send(owner, change(saved, damage)).text
    assert "Obnovené recepty: 1" in page and "Nepodařilo se obnovit: 1" in page
    assert "bez fotky: 1" in page  # change() leaves the photos out


@pytest.mark.parametrize("content", [b"", b"nonsense", b"PK\x03\x04broken"])
def test_wrong_file(owner, content):
    before = snapshot()
    response = send(owner, content)
    assert response.status_code == 422 and "není záloha" in response.text
    assert snapshot() == before


def test_interrupted_or_foreign_zip(owner):
    saved = owner.get("/zaloha/stahnout").content
    assert send(owner, saved[: len(saved) // 2]).status_code == 422
    for edit in (lambda c: c.update(format=2), lambda c: c.pop("recipes")):
        assert send(owner, change(saved, edit)).status_code == 422


def test_empty_collection(owner):
    delete_everything()
    assert "Obnovené recepty: 0" in send(owner, owner.get("/zaloha/stahnout").content).text


def test_only_the_owner_gets_the_backup(login, data):
    for who in ("friend", "good-friend"):
        friend = login(who)
        assert friend.get("/zaloha").status_code == 403
        assert friend.get("/zaloha/stahnout").status_code == 403
        assert "/zaloha" not in friend.get("/").text


def test_backup_with_the_key(client, data):
    response = client.get("/api/backup", headers={"Authorization": "Bearer test-key"})
    assert zipfile.is_zipfile(io.BytesIO(response.content))
