"""Who sees what. If one of these fails, do not deploy."""

import re

import pytest
from sqlmodel import select

from app import auth, recipes
from app.auth import Role
from app.config import settings
from app.main import app
from app.models import Recipe

OPEN_PATHS = {"/static", "/prihlaseni", "/odhlaseni", "/health", "/robots.txt"}


def all_paths():
    def walk(routes):
        for route in routes:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes)
            else:
                yield route.path

    return sorted(set(walk(app.routes)))


def test_every_other_page_needs_login(client, data):
    """Also catches pages added later that forget about login."""
    paths = [p for p in all_paths() if p not in OPEN_PATHS]
    assert {"/", "/recept/{slug}", "/foto/{photo_id}"} <= set(paths)
    for path in paths:
        url = re.sub(r"{\w+}", "1", path)
        if path.startswith(("/api", "/mcp")):
            for method in ("GET", "POST", "PATCH", "PUT", "DELETE"):
                assert client.request(method, url).status_code in (401, 405), (method, path)
            assert 401 in {
                client.request(m, url).status_code for m in ("GET", "POST", "PATCH", "PUT")
            }
        else:
            response = client.get(url)
            if response.status_code == 405:  # only accepts forms, tested below
                assert path in changing_paths()
                continue
            assert response.status_code == 303, path
            assert response.headers["location"] == "/prihlaseni", path


def changing_paths():
    def walk(routes):
        for route in routes:
            inner = getattr(route, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes)
            elif "POST" in (getattr(route, "methods", None) or ()):
                yield route.path

    return {p for p in walk(app.routes) if not p.startswith(("/api", "/mcp"))} - OPEN_PATHS


def test_friend_cannot_change_anything(client, login, data):
    """Also catches forms added later that forget to check for the owner."""
    paths = changing_paths()
    assert len(paths) >= 5
    before = login("owner").get("/recept/gulas").text
    for path in paths:
        url = path.replace("{slug}", "gulas")
        client.cookies.clear()
        assert client.post(url).headers["location"] == "/prihlaseni", path
        for who in ("friend", "good-friend"):
            assert login(who).post(url).status_code == 403, (who, path)
    for page in ("upravit", "smazat"):
        for who in ("friend", "good-friend"):
            assert login(who).get(f"/recept/gulas/{page}").status_code == 403
    assert login("owner").get("/recept/gulas").text == before


def test_friend_sees_no_controls(login, data):
    friend, owner = (
        login("friend").get("/recept/gulas").text,
        login("owner").get("/recept/gulas").text,
    )
    assert friend.count("<form") == 1  # only the logout button
    assert "upravit" not in friend
    assert owner.count("<form") > 3 and "/recept/gulas/upravit" in owner


def test_friend_gets_no_hint_about_private_tags(login, data):
    owner = login("owner")
    owner.post(
        "/recept/tajny/upravit", data={"title": "Tajný", "tags": "utajený", "private": "true"}
    )
    assert "utajený" in owner.get("/").text
    friend = login("friend")
    assert "utajený" not in friend.get("/").text
    for query in ("?hledat=tajny", "?stitek=utajený"):
        assert "Nic takového" in friend.get(f"/{query}").text


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},  # another app on fastapicloud.dev
        {"Sec-Fetch-Site": "", "Origin": "https://evil.fastapicloud.dev"},
        {"Sec-Fetch-Site": ""},
    ],
)
def test_forms_from_other_sites_are_refused(login, data, headers):
    owner = login("owner")
    assert owner.post("/recept/gulas/ochutnano", headers=headers).status_code == 403


def test_older_browsers_without_sec_fetch_site_work(login, data):
    headers = {"Sec-Fetch-Site": "", "Origin": "https://testserver"}
    assert login("owner").post("/recept/gulas/ochutnano", headers=headers).status_code == 303


def test_web_login_does_not_open_the_api(login, data):
    owner = login("owner")
    assert owner.get("/api/recipes").status_code == 401
    assert owner.post("/mcp", json={}).status_code == 401


def test_wrong_password(client):
    response = client.post("/prihlaseni", data={"password": "nope"})
    assert response.status_code == 401
    assert "set-cookie" not in response.headers


def test_cookie_is_protected(client):
    cookie = client.post("/prihlaseni", data={"password": "owner-password"}).headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie


def test_friend_sees_recipes_but_no_private_ones(login, data):
    friend = login("friend")
    assert "Guláš" in friend.get("/").text
    assert "Tajný" not in friend.get("/").text
    assert "víc papriky" in friend.get("/recept/gulas").text
    assert friend.get(f"/foto/{data.public_photo}").status_code == 200


def test_private_recipe_looks_missing_to_friend(login, data):
    friend = login("friend")
    hidden, missing = friend.get("/recept/tajny"), friend.get("/recept/neexistuje")
    assert hidden.status_code == missing.status_code == 404
    assert hidden.text == missing.text
    for query in ("", "?nahled=1"):
        assert friend.get(f"/foto/{data.private_photo}{query}").status_code == 404


def test_owner_sees_private_recipe(login, data):
    owner = login("owner")
    assert "Tajný recept" in owner.get("/").text
    assert "soukromé" in owner.get("/recept/tajny").text
    assert owner.get(f"/foto/{data.private_photo}").status_code == 200


def test_good_friend_sees_private_recipes_but_changes_nothing(login, data):
    good = login("good-friend")
    assert "Tajný recept" in good.get("/").text
    page = good.get("/recept/tajny")
    assert page.status_code == 200 and page.text.count("<form") == 1  # only the logout button
    assert good.get(f"/foto/{data.private_photo}").status_code == 200
    assert good.get("/api/recipes").status_code == 401


def test_shared_password_gives_the_smaller_rights(monkeypatch):
    monkeypatch.setattr(settings, "good_friend_password", "friend-password")
    assert auth.check_password("friend-password") is Role.friend
    monkeypatch.setattr(settings, "good_friend_password", "owner-password")
    assert auth.check_password("owner-password") is Role.owner
    monkeypatch.setattr(settings, "good_friend_password", "")
    assert auth.check_password("") is None


def test_every_new_role_must_be_allowed_to_see_private_recipes():
    """visible_to() hides private recipes unless the role is listed there."""
    hidden = [r for r in Role if "private" in str(recipes.visible_to(r, select(Recipe.id)))]
    assert hidden == [Role.friend]


def test_cdn_may_not_store_anything_private(login, data):
    owner = login("owner")
    for path in ("/", "/recept/tajny", f"/foto/{data.private_photo}"):
        assert owner.get(path).headers["cache-control"].startswith("private")


def test_friend_cannot_turn_into_owner(login, client, data):
    login("friend")
    token = client.cookies[auth.COOKIE]
    client.cookies.clear()
    client.cookies.set(auth.COOKIE, token.replace("friend", "owner"))
    assert client.get("/").status_code == 303


@pytest.mark.parametrize("token", ["", "x", "owner.1.x", "owner.99999999999.ž", "a.b.c.d"])
def test_bad_cookies(token):
    assert auth.read_token(token) is None


def test_changing_friend_password_logs_out_only_friends(monkeypatch):
    friend, owner = auth.make_token(Role.friend), auth.make_token(Role.owner)
    monkeypatch.setattr(settings, "friend_password", "new")
    assert auth.read_token(friend) is None
    assert auth.read_token(owner) is Role.owner


def test_friend_login_off_when_password_is_empty_or_shared(monkeypatch):
    token = auth.make_token(Role.friend)
    for password in ("", "owner-password"):
        monkeypatch.setattr(settings, "friend_password", password)
        assert auth.read_token(token) is None
        assert auth.check_password("friend-password") is None
        assert auth.check_password("") is None


def test_nobody_gets_in_when_not_configured(monkeypatch):
    for name in ("app_password", "session_secret"):
        with monkeypatch.context() as patch:
            patch.setattr(settings, name, "")
            assert auth.check_password("friend-password") is None
            assert auth.check_password("") is None


def test_guessing_is_limited(client):
    for _ in range(auth.MAX_FAILURES):
        client.post("/prihlaseni", data={"password": "nope"})
    assert client.post("/prihlaseni", data={"password": "owner-password"}).status_code == 429
