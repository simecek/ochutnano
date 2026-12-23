"""What the owner does on the web page."""

import datetime as dt
import re

import pytest
from sqlmodel import Session, select

from app import forms, recipes
from app.auth import Role
from app.db import get_engine
from app.models import Cooked, Recipe
from tests.conftest import jpeg


@pytest.fixture
def owner(login, data):
    return login("owner")


def load(slug: str = "gulas") -> Recipe:
    with Session(get_engine(), expire_on_commit=False) as session:
        return recipes.get_recipe(session, Role.owner, slug)


def test_list_search_and_tags(owner):
    assert "Guláš" in owner.get("/?hledat=GULAS").text
    assert "Nic takového" in owner.get("/?hledat=ryba").text
    page = owner.get("/?stitek=maso").text
    assert "Guláš" in page and "Tajný recept" not in page
    assert "ochutnáno 5. 12. 2026" in page


def test_last_cooked_comes_first(owner):
    with Session(get_engine()) as session:
        ids = {}
        for slug in ("a-davno", "b-nedavno", "c-nikdy", "d-nikdy-novejsi"):
            recipe = Recipe(slug=slug, title=slug)
            session.add(recipe)
            session.commit()
            ids[slug] = recipe.id
        session.add(Cooked(recipe_id=ids["b-nedavno"], date=dt.date(2026, 12, 20)))
        session.add(Cooked(recipe_id=ids["b-nedavno"], date=dt.date(2026, 1, 1)))
        session.add(Cooked(recipe_id=ids["a-davno"], date=dt.date(2026, 2, 1)))
        session.commit()

    def order():
        return re.findall(r'class="recipe-card" href="/recept/([^"]+)"', owner.get("/").text)

    never = ["d-nikdy-novejsi", "c-nikdy", "tajny"]
    assert order() == ["b-nedavno", "gulas", "a-davno", *never]
    owner.post("/recept/c-nikdy/ochutnano")
    owner.post("/recept/a-davno/ochutnano")
    assert order()[:3] == ["a-davno", "c-nikdy", "b-nedavno"]


def test_cook_and_take_back(owner):
    owner.post("/recept/gulas/ochutnano")
    owner.post("/recept/gulas/ochutnano")
    page = owner.get("/recept/gulas").text
    assert "Dnes ochutnáno" in page and "2×" in page
    owner.post("/recept/gulas/ochutnano/zrusit", data={"datum": recipes.today().isoformat()})
    page = owner.get("/recept/gulas").text
    assert "Dnes ochutnáno" not in page and "Naposledy 5. 12. 2026" in page


def test_rating_can_be_set_and_removed(owner):
    for pressed, expected in ((4, 4), (5, 5), (5, None)):
        owner.post("/recept/gulas/hodnoceni", data={"hodnoceni": pressed})
        assert load().rating == expected
    assert owner.post("/recept/gulas/hodnoceni", data={"hodnoceni": 9}).status_code == 422


def test_note(owner):
    owner.post("/recept/gulas/poznamka", data={"poznamka": " míň soli\r\nvíc kmínu "})
    assert load().note == "míň soli\nvíc kmínu"
    owner.post("/recept/gulas/poznamka", data={"poznamka": ""})
    assert load().note is None


def test_delete_needs_confirmation_and_removes_everything(owner, data):
    page = owner.get("/recept/gulas/smazat").text
    assert "Nejde to vrátit" in page and "poznámkou" in page and "(1×)" in page
    assert load() is not None, "opening the page must not delete anything"
    assert owner.post("/recept/gulas/smazat").headers["location"] == "/"
    assert load() is None
    assert owner.get(f"/foto/{data.public_photo}").status_code == 404
    with Session(get_engine()) as session:
        assert session.exec(select(Cooked)).all() == []
    assert owner.get("/recept/tajny").status_code == 200, "other recipes stay"


FORM = {
    "title": "Hovězí guláš",
    "tags": "Maso, české",
    "time_minutes": "150",
    "servings": "",
    "ingredients": "1 kg kližky\n\n# Příloha\n6 rohlíků",
    "steps": "# Orestujte\nCibuli dozlatova.\n\nDuste 2 hodiny.",
}


def test_edit(owner):
    response = owner.post("/recept/gulas/upravit", data=FORM, files={"photo": ("a.jpg", jpeg())})
    assert response.headers["location"] == "/recept/gulas"
    recipe = load()
    assert (recipe.title, recipe.tags, recipe.time_minutes) == (
        "Hovězí guláš",
        ["maso", "české"],
        150,
    )
    assert recipe.ingredients == [
        {"heading": None, "items": ["1 kg kližky"]},
        {"heading": "Příloha", "items": ["6 rohlíků"]},
    ]
    assert recipe.steps[0] == {"heading": "Orestujte", "text": "Cibuli dozlatova."}
    assert recipe.steps[1] == {"heading": None, "text": "Duste 2 hodiny."}
    assert recipe.note == "víc papriky", "the form must not touch the note"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"title": " "}, "Název chybí"),
        ({"time_minutes": "hodinu"}, "Čas zadej"),
        ({"source_url": "javascript:alert(1)"}, "Odkaz na zdroj"),
        ({"steps": "# Jen nadpis"}, "nemá text"),
    ],
)
def test_mistakes_keep_what_was_written(owner, change, message):
    response = owner.post("/recept/gulas/upravit", data={**FORM, **change})
    assert response.status_code == 422
    assert message in response.text and "1 kg kližky" in response.text
    assert load().title == "Guláš"


def test_bad_photo_keeps_the_text_and_old_photo(owner, data):
    files = {"photo": ("a.jpg", b"not a photo")}
    response = owner.post("/recept/gulas/upravit", data=FORM, files=files)
    assert "fotku nejde použít" in response.text
    assert load().title == "Hovězí guláš"
    assert owner.get(f"/foto/{data.public_photo}").status_code == 200


def test_saving_without_changes_changes_nothing(owner):
    """Even for text that the form cannot show exactly."""
    ingredients = [{"heading": "A", "items": ["1"]}, {"heading": None, "items": ["2"]}]
    steps = [{"heading": None, "text": "První.\n\nPořád první."}]
    with Session(get_engine()) as session:
        recipe = recipes.get_recipe(session, Role.owner, "gulas")
        recipe.ingredients, recipe.steps = ingredients, steps
        session.commit()
        session.refresh(recipe)
        form = {k: str(v) for k, v in forms.from_recipe(recipe).items() if k != "private"}
    form = {k: v.replace("\n", "\r\n") for k, v in form.items()}  # as browsers send it
    assert owner.post("/recept/gulas/upravit", data=form).status_code == 303
    assert (load().ingredients, load().steps) == (ingredients, steps)


def test_ingredients_survive_a_round_trip():
    groups = [{"heading": "A", "items": ["1", "2"]}, {"heading": None, "items": ["3"]}]
    assert forms.text_to_ingredients(forms.ingredients_to_text(groups)) == groups
