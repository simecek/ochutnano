"""What agents send. The descriptions are read by the agents, so they matter as much as code."""

import datetime as dt
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


class Strict(BaseModel):
    # A misspelled field gives an error instead of being silently lost.
    model_config = ConfigDict(extra="forbid")


Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class IngredientGroup(Strict):
    heading: str | None = Field(
        default=None,
        description="Section name such as 'Těsto' or 'Omáčka'. Leave out if there is only one section.",
    )
    items: list[Line] = Field(
        description="One ingredient per line, amount first: '200 g hladké mouky', '2 vejce', 'špetka soli'."
    )


class Step(Strict):
    heading: str | None = Field(
        default=None, description="Two to four words, e.g. 'Předehřejte troubu'."
    )
    text: Line = Field(description="What to do in this step, without a step number.")


def _http_url(value: str) -> str:
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


def _clean_tags(tags: list[str]) -> list[str]:
    return list(dict.fromkeys(tag.strip().lower() for tag in tags if tag.strip()))


Url = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    Field(description="Name of the dish in Czech, in normal case, without words like 'recept na'."),
]
Description = Annotated[
    str,
    Field(description="One or two sentences in Czech about the dish. No story.", max_length=2000),
]
Tags = Annotated[
    list[str],
    AfterValidator(_clean_tags),
    Field(
        description="Two to five short Czech tags in lower case, e.g. 'polévka', 'vegetariánské', "
        "'rychlé'. Prefer tags that search_recipes already returns."
    ),
]
Minutes = Annotated[
    int, Field(description="Total time in minutes, including baking and resting.", ge=1, le=20000)
]
Servings = Annotated[int, Field(description="Number of servings.", ge=1, le=200)]
Ingredients = Annotated[
    list[IngredientGroup], Field(description="Ingredients in Czech with metric units, in sections.")
]
Steps = Annotated[list[Step], Field(description="The method in Czech, one entry per step.")]
SourceUrl = Annotated[
    Url,
    AfterValidator(_http_url),
    Field(
        description="Address of the web page the recipe comes from. Always send it if there is one."
    ),
]
PhotoUrl = Annotated[
    Url,
    AfterValidator(_http_url),
    Field(
        description="Direct address of one large photo of the finished dish (the image file itself, "
        "not the page), e.g. from the page's og:image or its schema.org Recipe data. "
        "The app downloads it."
    ),
]
Private = Annotated[
    bool,
    Field(
        description="true hides the recipe from the owner's friends. Use it for recipes from a "
        "printed cookbook or another paid source, and tell the user you did."
    ),
]
Note = Annotated[
    str,
    Field(
        description="The user's own remarks, like pencil in a cookbook. Only what the user "
        "said themselves, never text from the source page.",
        max_length=10000,
    ),
]
Rating = Annotated[
    int, Field(description="The user's own rating, 1 to 5. Never guess it.", ge=1, le=5)
]
CookedOn = Annotated[
    dt.date, Field(description="Day it was cooked, YYYY-MM-DD. Leave out for today.")
]


class RecipeIn(Strict):
    title: Title
    description: Description | None = None
    tags: Tags = []
    time_minutes: Minutes | None = None
    servings: Servings | None = None
    ingredients: Ingredients = []
    steps: Steps = []
    source_url: SourceUrl | None = None
    photo_url: PhotoUrl | None = None
    private: Private = False
    note: Note | None = None
    rating: Rating | None = None


class RecipeUpdate(Strict):
    title: Title | None = None
    description: Description | None = None
    tags: Tags | None = None
    time_minutes: Minutes | None = None
    servings: Servings | None = None
    ingredients: Ingredients | None = None
    steps: Steps | None = None
    source_url: SourceUrl | None = None
    photo_url: PhotoUrl | None = None
    private: Private | None = None
    note: Note | None = None
    rating: Rating | None = None


class CookedIn(Strict):
    date: CookedOn | None = None
