"""Reading recipes. Everything that shows a recipe goes through visible_to(),
so a private recipe cannot reach a friend by accident."""

import datetime as dt

from sqlmodel import Session, select

from app.auth import Role
from app.models import Cooked, Photo, Recipe


def visible_to(role: Role, statement):
    """Limit a query that includes Recipe to what this role may see."""
    return statement if role is Role.owner else statement.where(Recipe.private.is_(False))


def list_recipes(session: Session, role: Role) -> list[Recipe]:
    return list(session.exec(visible_to(role, select(Recipe)).order_by(Recipe.title)))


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
