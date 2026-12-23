"""Everything the app does with recipes. Web pages, the API and MCP all use these functions.

Everything that shows a recipe goes through visible_to(), so a private recipe cannot reach
a friend by accident."""

import datetime as dt
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import photos
from app.auth import Role
from app.config import settings
from app.models import Cooked, Photo, Recipe
from app.schemas import RecipeIn, RecipeUpdate

TRACKING = re.compile(r"^(utm_.*|igsh|igshid|img_index|fbclid|gclid|mc_cid|mc_eid)$", re.IGNORECASE)


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


# --- Small helpers ---


def today() -> dt.date:
    """The server runs in UTC, the kitchen does not."""
    return dt.datetime.now(ZoneInfo("Europe/Prague")).date()


def plain(text: str) -> str:
    """'Kuře NA PAPRICE' -> 'kure na paprice'"""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def clean_url(url: str) -> str:
    """The same page always gets the same address, however the link was shared."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, True) if not TRACKING.match(k)]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def page_url(recipe: Recipe) -> str:
    return f"{settings.fastapi_public_url.rstrip('/')}/recept/{recipe.slug}"


def _free_slug(session: Session, title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", plain(title)).strip("-")[:80].strip("-") or "recept"
    taken = set(session.exec(select(Recipe.slug).where(Recipe.slug.startswith(base))))
    slug, number = base, 2
    while slug in taken:
        slug, number = f"{base}-{number}", number + 1
    return slug


# --- Reading ---


def visible_to(role: Role, statement):
    """Limit a query that includes Recipe to what this role may see."""
    if role in (Role.owner, Role.good_friend):
        return statement
    return statement.where(Recipe.private.is_(False))


def list_recipes(session: Session, role: Role, query: str = "") -> list[Recipe]:
    """Last cooked first, then the ones never cooked, newest first.
    All words must appear somewhere in the recipe; accents and case do not matter."""
    last = (
        select(
            Cooked.recipe_id, func.max(Cooked.date).label("date"), func.max(Cooked.id).label("id")
        )
        .group_by(Cooked.recipe_id)
        .subquery()
    )
    statement = select(Recipe).outerjoin(last, last.c.recipe_id == Recipe.id)
    order = (
        last.c.date.desc().nulls_last(),
        last.c.id.desc(),
        Recipe.created_at.desc(),
        Recipe.id.desc(),
    )
    found = session.exec(visible_to(role, statement).order_by(*order)).all()
    words = plain(query).split()

    def text(recipe: Recipe) -> str:
        items = [item for group in recipe.ingredients for item in group["items"]]
        return plain(" ".join([recipe.title, recipe.description or "", *recipe.tags, *items]))

    return [r for r in found if not words or all(w in text(r) for w in words)]


def get_recipe(session: Session, role: Role, slug: str) -> Recipe | None:
    return session.exec(visible_to(role, select(Recipe).where(Recipe.slug == slug))).first()


def get_photo(session: Session, role: Role, photo_id: int, thumb: bool) -> bytes | None:
    column = Photo.thumb if thumb else Photo.large
    statement = select(column).join(Recipe).where(Photo.id == photo_id)
    return session.exec(visible_to(role, statement)).first()


def photo_id(session: Session, recipe: Recipe) -> int | None:
    return session.exec(select(Photo.id).where(Photo.recipe_id == recipe.id)).first()


def cooked_dates(session: Session, recipe: Recipe) -> list[dt.date]:
    """Newest first."""
    statement = select(Cooked.date).where(Cooked.recipe_id == recipe.id)
    return list(session.exec(statement.order_by(Cooked.date.desc(), Cooked.id.desc())))


def tag_counts(found: list[Recipe]) -> list[tuple[str, int]]:
    """Most used first."""
    counts = Counter(tag for recipe in found for tag in recipe.tags)
    return sorted(counts.items(), key=lambda item: (-item[1], plain(item[0])))


@dataclass
class Card:
    recipe: Recipe
    photo_id: int | None
    times_cooked: int
    last_cooked: dt.date | None


def cards(session: Session, found: list[Recipe]) -> list[Card]:
    """Adds photos and history to recipes that were already checked by visible_to()."""
    photo_ids = dict(session.exec(select(Photo.recipe_id, Photo.id)).all())
    history = {
        recipe_id: (count, last)
        for recipe_id, count, last in session.exec(
            select(Cooked.recipe_id, func.count(), func.max(Cooked.date)).group_by(Cooked.recipe_id)
        )
    }
    return [Card(r, photo_ids.get(r.id), *history.get(r.id, (0, None))) for r in found]


# --- Changes made on the web page ---


def edit(session: Session, recipe: Recipe, data: RecipeIn) -> None:
    """Replace everything the edit form shows. Note, rating and photo have their own controls."""
    values = data.model_dump(exclude={"photo_url", "note", "rating"})
    if values["source_url"]:
        values["source_url"] = clean_url(values["source_url"])
    for name, value in values.items():
        setattr(recipe, name, value)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("Another recipe already has this source_url.") from error


def store_photo(session: Session, recipe_id: int, data: bytes) -> None:
    """Replaces the old photo. Raises PhotoError if the data is not an image."""
    large, thumb = photos.shrink(data)
    old = session.exec(select(Photo).where(Photo.recipe_id == recipe_id)).first()
    if old:
        session.delete(old)
        session.flush()
    session.add(Photo(recipe_id=recipe_id, large=large, thumb=thumb))
    session.commit()


def delete(session: Session, recipe: Recipe) -> None:
    """For good. The database removes the photo and the cooking history with it."""
    session.delete(recipe)
    session.commit()


def unmark_cooked(session: Session, recipe: Recipe, date: dt.date) -> None:
    for cooked in session.exec(
        select(Cooked).where(Cooked.recipe_id == recipe.id, Cooked.date == date)
    ):
        session.delete(cooked)
    session.commit()


# --- For agents: they act for the owner and get plain dictionaries ---


def search(session: Session, query: str = "") -> list[dict]:
    return [
        {
            "slug": card.recipe.slug,
            "title": card.recipe.title,
            "tags": card.recipe.tags,
            "time_minutes": card.recipe.time_minutes,
            "servings": card.recipe.servings,
            "rating": card.recipe.rating,
            "private": card.recipe.private,
            "times_cooked": card.times_cooked,
            "last_cooked": card.last_cooked,
            "url": page_url(card.recipe),
        }
        for card in cards(session, list_recipes(session, Role.owner, query))
    ]


def _require(session: Session, slug: str) -> Recipe:
    recipe = get_recipe(session, Role.owner, slug)
    if recipe is None:
        raise NotFound(f"There is no recipe '{slug}'. Use search_recipes to find the right slug.")
    return recipe


def details(session: Session, slug: str) -> dict:
    recipe = _require(session, slug)
    dates = cooked_dates(session, recipe)
    return {
        **recipe.model_dump(exclude={"id"}),
        "has_photo": photo_id(session, recipe) is not None,
        "times_cooked": len(dates),
        "cooked_dates": dates,
        "url": page_url(recipe),
    }


def _by_source(session: Session, url: str) -> Recipe | None:
    return session.exec(select(Recipe).where(Recipe.source_url == url)).first()


def _save_photo(session: Session, recipe_id: int, url: str) -> str:
    """The recipe is already saved, so a bad photo never loses it."""
    try:
        store_photo(session, recipe_id, photos.download(url))
    except photos.PhotoError as error:
        return f"not saved: {error}. Try another photo_url with update_recipe."
    return "saved"


def _exists(recipe: Recipe) -> dict:
    return {
        "status": "already_exists",
        "slug": recipe.slug,
        "title": recipe.title,
        "url": page_url(recipe),
        "message": "This page was added before. Nothing was changed.",
    }


def add(session: Session, data: RecipeIn) -> dict:
    values = data.model_dump(exclude={"photo_url"})
    if data.source_url:
        values["source_url"] = clean_url(data.source_url)
        if existing := _by_source(session, values["source_url"]):
            return _exists(existing)
    for _ in range(3):
        recipe = Recipe(**values, slug=_free_slug(session, data.title))
        session.add(recipe)
        try:
            session.commit()
            break
        except IntegrityError:  # someone added the same page or name at the same moment
            session.rollback()
            if data.source_url and (existing := _by_source(session, values["source_url"])):
                return _exists(existing)
    else:
        raise Conflict("The recipe could not be saved, try again.")
    result = {
        "status": "added",
        "slug": recipe.slug,
        "title": recipe.title,
        "private": recipe.private,
        "url": page_url(recipe),
    }
    photo = _save_photo(session, recipe.id, data.photo_url) if data.photo_url else "none given"
    return {**result, "photo": photo}


def update(session: Session, slug: str, data: RecipeUpdate) -> dict:
    """Change only what was sent. The slug stays, so links keep working."""
    recipe = _require(session, slug)
    values = {k: v for k, v in data.model_dump(exclude={"photo_url"}).items() if v is not None}
    if "source_url" in values:
        values["source_url"] = clean_url(values["source_url"])
    for name, value in values.items():
        # An empty text removes the description or the note.
        setattr(recipe, name, None if value == "" else value)
    session.add(recipe)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise Conflict("Another recipe already has this source_url.") from error
    result = {"status": "updated", "slug": slug, "changed": sorted(values), "url": page_url(recipe)}
    if data.photo_url:
        result["photo"] = _save_photo(session, recipe.id, data.photo_url)
    return result


def upload_photo(session: Session, slug: str, data: bytes) -> dict:
    recipe = _require(session, slug)
    store_photo(session, recipe.id, data)
    return {"slug": slug, "photo": "saved", "url": page_url(recipe)}


def mark_cooked(session: Session, slug: str, date: dt.date | None = None) -> dict:
    """Once per day at most, so an agent that repeats the call does no harm."""
    recipe = _require(session, slug)
    date = date or today()
    dates = cooked_dates(session, recipe)
    if date not in dates:
        session.add(Cooked(recipe_id=recipe.id, date=date))
        session.commit()
        dates.append(date)
    return {"slug": slug, "cooked_on": date, "times_cooked": len(dates), "url": page_url(recipe)}
