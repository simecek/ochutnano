"""The whole collection in one ZIP: recepty.json and the photos as ordinary image files.

It is readable without this app. Restoring only adds what is missing and never overwrites.
A backup too large to upload on the web page can be restored from your own computer:
DATABASE_URL=... uv run python -m app.backup zaloha.zip"""

import datetime as dt
import json
import sys
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

from pydantic import Field, ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, or_, select

from app import photos
from app.db import get_engine
from app.models import Cooked, Photo, Recipe
from app.recipes import cooked_dates
from app.schemas import RecipeIn

FORMAT = 1
LIST = "recepty.json"
MAX_LIST_BYTES = 50 * 1024 * 1024


class BackupError(Exception):
    pass


class SavedRecipe(RecipeIn):
    slug: str = Field(pattern=r"^[a-z0-9-]{1,100}$")
    created_at: dt.datetime
    updated_at: dt.datetime
    cooked: list[dt.date] = Field(default_factory=list)
    photo: str | None = None


@dataclass
class Result:
    added: int = 0
    already_there: int = 0
    failed: int = 0
    photos_failed: int = 0


# --- Saving ---


class _Pipe:
    """Lets zipfile write into a stream, so that all photos are never in memory at once."""

    def __init__(self):
        self.data = bytearray()

    def write(self, chunk) -> int:
        self.data += chunk
        return len(chunk)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        data, self.data = bytes(self.data), bytearray()
        return data


def export() -> Iterator[bytes]:
    pipe = _Pipe()
    # Its own session: this runs while the response is already being sent.
    with Session(get_engine()) as session, zipfile.ZipFile(pipe, "w") as archive:
        with_photo = set(session.exec(select(Photo.recipe_id)))
        found = session.exec(select(Recipe).order_by(Recipe.created_at, Recipe.id)).all()
        names = {r.id: f"fotky/{r.slug}.webp" for r in found if r.id in with_photo}
        content = {
            "format": FORMAT,
            "saved_at": dt.datetime.now(dt.UTC).isoformat(),
            "recipes": [
                {
                    **recipe.model_dump(mode="json", exclude={"id"}),
                    "cooked": [date.isoformat() for date in cooked_dates(session, recipe)],
                    "photo": names.get(recipe.id),
                }
                for recipe in found
            ],
        }
        text = json.dumps(content, ensure_ascii=False, indent=2)
        archive.writestr(LIST, text, zipfile.ZIP_DEFLATED)
        yield pipe.take()
        for recipe_id, name in names.items():
            image = session.exec(select(Photo.large).where(Photo.recipe_id == recipe_id)).first()
            if image:
                archive.writestr(name, image)
                yield pipe.take()
    yield pipe.take()  # the table of contents; without it an interrupted download will not open


# --- Restoring ---


def _read(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    if archive.getinfo(name).file_size > limit:
        raise BackupError(f"{name} is too large")
    return archive.read(name)


def restore(session: Session, file: BinaryIO) -> Result:
    try:
        with zipfile.ZipFile(file) as archive:
            content = json.loads(_read(archive, LIST, MAX_LIST_BYTES))
            if not isinstance(content, dict) or content.get("format") != FORMAT:
                raise BackupError("unknown format")
            result = Result()
            for item in content["recipes"]:
                _restore_one(session, archive, item, result)
            return result
    except (zipfile.BadZipFile, KeyError, TypeError, ValueError) as error:
        raise BackupError("this is not a backup of Ochutnáno") from error


def _restore_one(session: Session, archive: zipfile.ZipFile, item: dict, result: Result) -> None:
    try:
        saved = SavedRecipe.model_validate(item)
    except ValidationError:
        result.failed += 1
        return
    same = Recipe.slug == saved.slug
    if saved.source_url:
        same = or_(same, Recipe.source_url == saved.source_url)
    if session.exec(select(Recipe.id).where(same)).first():
        result.already_there += 1
        return
    recipe = Recipe(**saved.model_dump(exclude={"photo_url", "cooked", "photo"}))
    session.add(recipe)
    try:
        session.flush()
        session.add_all(
            Cooked(recipe_id=recipe.id, date=date) for date in sorted(set(saved.cooked))
        )
        if saved.photo:
            try:
                large, thumb = photos.reuse(_read(archive, saved.photo, photos.MAX_BYTES))
                session.add(Photo(recipe_id=recipe.id, large=large, thumb=thumb))
            except (photos.PhotoError, BackupError, KeyError, zipfile.BadZipFile):
                result.photos_failed += 1
        session.commit()
    except IntegrityError:
        session.rollback()
        result.failed += 1
        return
    result.added += 1


if __name__ == "__main__":
    from app.db import migrate

    migrate()
    with open(sys.argv[1], "rb") as backup, Session(get_engine()) as db:
        print(restore(db, backup))
