from datetime import datetime

from sqlalchemy import CheckConstraint, Column, DateTime, Text, func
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
