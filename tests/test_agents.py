"""Agents: REST API and MCP server."""

import json

import pytest

from app import agents, photos, recipes
from app.config import settings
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


def test_api_describes_itself(api):
    description = api.get("/api/openapi.json").json()
    assert "/api/recipes/{slug}" in description["paths"]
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
