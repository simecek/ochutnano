"""Agents: REST API and MCP server."""

import json
import time
from io import BytesIO

import pytest
from PIL import Image
from sqlmodel import Session, select

from app import agents, auth, photos, recipes
from app.config import settings
from app.db import get_engine
from app.models import Photo, Recipe
from tests.conftest import jpeg

KEY = {"Authorization": "Bearer test-key"}
DHAL = {
    "title": "Dhal z červené čočky",
    "tags": ["Indické", "indické ", "levné"],
    "servings": 4,
    "ingredients": [{"heading": "Základ", "items": ["250 g červené čočky", "1 cibule"]}],
    "steps": [{"heading": "Uvařte", "text": "Vařte 10 minut."}],
    "source_url": "https://Example.com/dhal/?utm_source=x&igsh=abc&id=7#komentare",
}


@pytest.fixture
def api(client, data):
    client.headers.update(KEY)
    return client


@pytest.fixture
def mcp(api):
    """Talks to /mcp the way an agent does."""

    def call(method: str, params: dict | None = None) -> dict:
        response = api.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["result"]

    return call


def tool(mcp, name: str, **arguments):
    result = mcp("tools/call", {"name": name, "arguments": arguments})
    [content] = result["content"]
    if result.get("isError"):
        return content["text"], True
    assert "\\u" not in content["text"], "Czech letters should be readable"
    return json.loads(content["text"]), False


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer nope", "Basic test-key", "Bearer ž"])
def test_wrong_key(client, header):
    for call in (
        client.get("/api/recipes", headers={"Authorization": header.encode()}),
        client.post("/mcp", headers={"Authorization": header.encode()}, json={}),
    ):
        assert call.status_code == 401


def test_no_key_configured_means_no_access(monkeypatch):
    monkeypatch.setattr(settings, "api_key", "")
    assert not agents.key_is_valid("Bearer ")
    assert not agents.key_is_valid("Bearer test-key")


def test_add_get_and_find(api):
    added = api.post("/api/recipes", json=DHAL).json()
    assert added["status"] == "added"
    assert added["slug"] == "dhal-z-cervene-cocky"
    assert added["url"] == "https://ochutnano.test/recept/dhal-z-cervene-cocky"
    recipe = api.get("/api/recipes/dhal-z-cervene-cocky").json()
    assert recipe["tags"] == ["indické", "levné"]
    assert recipe["source_url"] == "https://example.com/dhal?id=7"
    assert recipe["ingredients"][0]["items"][0] == "250 g červené čočky"
    for query, count in (("cervene COCK", 1), ("cibule", 1), ("cibule maso", 0), ("", 3)):
        assert len(api.get("/api/recipes", params={"query": query}).json()) == count, query


def test_title_alone_is_enough_and_slugs_do_not_clash(api):
    slugs = [api.post("/api/recipes", json={"title": "Bábovka"}).json()["slug"] for _ in range(3)]
    assert slugs == ["babovka", "babovka-2", "babovka-3"]
    assert api.post("/api/recipes", json={"title": "寿司"}).json()["slug"] == "recept"


def test_same_page_is_not_added_twice(api):
    api.post("/api/recipes", json=DHAL)
    again = {**DHAL, "title": "Jiný název", "source_url": "https://example.com/dhal?id=7&fbclid=1"}
    result = api.post("/api/recipes", json=again).json()
    assert (result["status"], result["title"]) == ("already_exists", DHAL["title"])


def test_update_changes_only_what_was_sent(api):
    api.patch("/api/recipes/gulas", json={"servings": 6})
    recipe = api.get("/api/recipes/gulas").json()
    assert (recipe["servings"], recipe["note"], recipe["tags"]) == (6, "víc papriky", ["maso"])
    api.patch("/api/recipes/gulas", json={"note": "", "private": True})
    recipe = api.get("/api/recipes/gulas").json()
    assert (recipe["note"], recipe["private"], recipe["servings"]) == (None, True, 6)


def test_mistakes_get_clear_answers(api):
    assert api.patch("/api/recipes/gulas", json={"porce": 6}).status_code == 422
    assert api.patch("/api/recipes/gulas", json={"rating": 6}).status_code == 422
    assert api.get("/api/recipes/nic").status_code == 404
    assert "search_recipes" in api.get("/api/recipes/nic").json()["error"]
    api.post("/api/recipes", json=DHAL)
    taken = api.patch("/api/recipes/gulas", json={"source_url": DHAL["source_url"]})
    assert taken.status_code == 409


def test_cooked_counts_once_a_day(api):
    for _ in range(2):
        result = api.post("/api/recipes/gulas/cooked").json()
    assert (result["times_cooked"], result["cooked_on"]) == (2, recipes.today().isoformat())
    result = api.post("/api/recipes/gulas/cooked", json={"date": "2026-11-01"}).json()
    assert result["times_cooked"] == 3


def test_photo_is_saved_and_replaced(api, monkeypatch):
    monkeypatch.setattr(photos, "download", lambda url: jpeg())
    photo = {"photo_url": "https://example.com/a.jpg"}
    assert api.post("/api/recipes", json={**DHAL, **photo}).json()["photo"] == "saved"
    assert api.patch("/api/recipes/gulas", json=photo).json()["photo"] == "saved"
    assert api.get("/api/recipes/gulas").json()["has_photo"]


def test_bad_photo_does_not_lose_the_recipe(api, monkeypatch):
    monkeypatch.setattr(photos, "download", lambda url: b"<html>not a photo</html>")
    result = api.post("/api/recipes", json={**DHAL, "photo_url": "https://example.com/a"}).json()
    assert result["status"] == "added"
    assert "not a usable image" in result["photo"]


def upload_path(mcp, slug: str) -> str:
    answer, failed = tool(mcp, "get_photo_upload_url", slug=slug)
    assert not failed
    assert answer["upload_url"].startswith("https://ochutnano.test/api/recipes/")
    return answer["upload_url"].removeprefix("https://ochutnano.test")


def test_photo_file_is_uploaded_without_the_key(api, mcp, data):
    path = upload_path(mcp, "tajny")
    del api.headers["Authorization"]
    result = api.put(path, content=jpeg(800, 600))
    assert (result.status_code, result.json()["photo"]) == (200, "saved")
    with Session(get_engine()) as session:
        [photo] = session.exec(select(Photo).join(Recipe).where(Recipe.slug == "tajny")).all()
    assert photo.id != data.private_photo, "the old photo is replaced"
    assert Image.open(BytesIO(photo.large)).size == (800, 600)


def test_photo_file_is_uploaded_with_the_key(api):
    assert api.put("/api/recipes/gulas/photo", content=jpeg()).status_code == 200
    assert api.put("/api/recipes/nic/photo", content=jpeg()).status_code == 404


def test_upload_address_opens_nothing_else(api, mcp, monkeypatch):
    path = upload_path(mcp, "gulas")
    token = path.partition("token=")[2]
    cookie = auth.make_token(auth.Role.owner)
    expires, _, signature = token.partition(".")
    del api.headers["Authorization"]
    for bad in (
        path.replace("gulas", "tajny"),
        path.replace(expires, str(int(expires) + 1)),
        path.replace(signature, "ž"),
        path.partition("?")[0],
        f"/api/recipes/gulas/photo?token={cookie}",
    ):
        assert api.put(bad, content=jpeg()).status_code == 401, bad
    assert api.get(f"/api/recipes/gulas?token={token}").status_code == 401
    assert auth.read_token(token) is None
    with monkeypatch.context() as patch:
        patch.setattr(settings, "api_key", "new-key")
        assert api.put(path, content=jpeg()).status_code == 401, "a new key ends old addresses"
    now = time.time()
    monkeypatch.setattr(agents.time, "time", lambda: now + agents.UPLOAD_SECONDS + 5)
    assert api.put(path, content=jpeg()).status_code == 401, "expired"


def test_bad_upload_keeps_the_old_photo(api, data, monkeypatch):
    result = api.put("/api/recipes/gulas/photo", content=b"<html>not a photo</html>")
    assert result.status_code == 422 and "not a usable image" in result.json()["error"]
    monkeypatch.setattr(photos, "MAX_BYTES", 1000)
    assert api.put("/api/recipes/gulas/photo", content=jpeg()).status_code == 413
    with Session(get_engine()) as session:
        assert session.get(Photo, data.public_photo)


def test_no_upload_without_a_session_secret(mcp, monkeypatch):
    token = agents.make_upload_token("gulas")
    monkeypatch.setattr(settings, "session_secret", "")
    assert not agents.upload_token_is_valid("gulas", token)
    message, failed = tool(mcp, "get_photo_upload_url", slug="gulas")
    assert failed and "SESSION_SECRET" in message


def test_api_describes_itself(api):
    description = api.get("/api/openapi.json").json()
    assert {"/api/recipes/{slug}", "/api/recipes/{slug}/photo"} <= set(description["paths"])
    assert "Write in Czech" in description["info"]["description"]


def test_mcp_introduces_itself(mcp):
    hello = mcp(
        "initialize",
        {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    )
    assert "Translate" in hello["instructions"]
    tools = {t["name"]: t for t in mcp("tools/list")["tools"]}
    assert set(tools) == {
        "search_recipes",
        "get_recipe",
        "add_recipe",
        "update_recipe",
        "mark_cooked",
        "get_photo_upload_url",
    }
    for entry in tools.values():
        assert len(entry["description"]) > 60
        for name, schema in entry["inputSchema"].get("properties", {}).items():
            assert "description" in json.dumps(schema), (entry["name"], name)


def test_mcp_tools(mcp):
    added, _ = tool(mcp, "add_recipe", **DHAL)
    assert added["status"] == "added"
    found, _ = tool(mcp, "search_recipes", query="cock")
    assert [r["slug"] for r in found["recipes"]] == [added["slug"]]
    updated, _ = tool(mcp, "update_recipe", slug=added["slug"], note="míň oleje")
    assert updated["changed"] == ["note"]
    recipe, _ = tool(mcp, "get_recipe", slug=added["slug"])
    assert (recipe["note"], recipe["servings"]) == ("míň oleje", 4)
    cooked, _ = tool(mcp, "mark_cooked", slug=added["slug"])
    assert cooked["times_cooked"] == 1


def test_mcp_errors_help_the_agent(mcp):
    message, failed = tool(mcp, "get_recipe", slug="nic")
    assert failed and "search_recipes" in message
    message, failed = tool(mcp, "add_recipe", title="X", ingredients="mouka", steps=[])
    assert failed and "ingredients" in message


def test_mcp_never_keeps_a_connection_open(api):
    """An open stream would keep the app awake and use up the free hours."""
    response = api.get("/mcp", headers={"Accept": "text/event-stream"})
    assert response.status_code == 405
