import datetime as dt
from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, LargeBinary, Text, false, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel


class Recipe(SQLModel, table=True):
    __table_args__ = (CheckConstraint("rating BETWEEN 1 AND 5", name="recipe_rating_1_to_5"),)

    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(sa_column=Column(Text, unique=True, nullable=False))
    title: str = Field(sa_column=Column(Text, nullable=False))
    description: str | None = Field(default=None, sa_column=Column(Text))
    tags: list[str] = Field(
        default_factory=list, sa_column=Column(ARRAY(Text), nullable=False, server_default="{}")
    )
    time_minutes: int | None = None
    servings: int | None = None
    # [{"heading": "Těsto" | null, "items": ["200 g hladké mouky", ...]}, ...]
    ingredients: list[dict] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    # [{"heading": "Předehřejte troubu" | null, "text": "..."}, ...]
    steps: list[dict] = Field(
        default_factory=list, sa_column=Column(JSONB, nullable=False, server_default="[]")
    )
    source_url: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    rating: int | None = None
    note: str | None = Field(default=None, sa_column=Column(Text))
    # Hidden from friends. Use app/recipes.py to read recipes, it takes care of this.
    private: bool = Field(default=False, sa_column_kwargs={"server_default": false()})
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=False, server_default=func.now()),
    )
    updated_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
        ),
    )


class Photo(SQLModel, table=True):
    """One photo per recipe. A new photo gets a new id, so browsers can cache it forever."""

    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(foreign_key="recipe.id", ondelete="CASCADE", unique=True)
    large: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    thumb: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class Cooked(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    recipe_id: int = Field(foreign_key="recipe.id", ondelete="CASCADE", index=True)
    date: dt.date
