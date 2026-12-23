"""The edit form shows ingredients and steps as plain text, one per line or paragraph.
A line starting with # is a heading."""

import re

from pydantic import ValidationError

from app.models import Recipe
from app.schemas import RecipeIn

MESSAGES = {
    "title": "Název chybí, nebo je moc dlouhý.",
    "description": "Popis je moc dlouhý.",
    "time_minutes": "Čas zadej jako celé číslo v minutách.",
    "servings": "Porce zadej jako celé číslo.",
    "source_url": "Odkaz na zdroj musí začínat https:// nebo http://.",
    "ingredients": "Některý řádek ingrediencí je moc dlouhý.",
    "steps": "Některý krok nemá text, nebo je moc dlouhý.",
}


def ingredients_to_text(groups: list[dict]) -> str:
    blocks = []
    for number, group in enumerate(groups):
        heading = group.get("heading")
        first = [f"# {heading}"] if heading else ["#"] if number else []
        blocks.append("\n".join([*first, *group["items"]]))
    return "\n\n".join(blocks)


def text_to_ingredients(text: str) -> list[dict]:
    groups: list[dict] = []
    for line in filter(None, map(str.strip, text.splitlines())):
        if line.startswith("#"):
            groups.append({"heading": line.lstrip("# ") or None, "items": []})
        else:
            if not groups:
                groups.append({"heading": None, "items": []})
            groups[-1]["items"].append(line)
    return [group for group in groups if group["items"] or group["heading"]]


def steps_to_text(steps: list[dict]) -> str:
    return "\n\n".join(
        f"# {step['heading']}\n{step['text']}" if step.get("heading") else step["text"]
        for step in steps
    )


def text_to_steps(text: str) -> list[dict]:
    steps = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        first, _, rest = block.strip().partition("\n")
        if first.startswith("#"):
            steps.append({"heading": first.lstrip("# ") or None, "text": rest.strip()})
        elif block.strip():
            steps.append({"heading": None, "text": block.strip()})
    return steps


def from_recipe(recipe: Recipe) -> dict:
    """What the form shows when it opens."""
    return {
        "title": recipe.title,
        "description": recipe.description or "",
        "tags": ", ".join(recipe.tags),
        "time_minutes": recipe.time_minutes or "",
        "servings": recipe.servings or "",
        "ingredients": ingredients_to_text(recipe.ingredients),
        "steps": steps_to_text(recipe.steps),
        "source_url": recipe.source_url or "",
        "private": recipe.private,
    }


def _same_text(a: str, b: str) -> bool:
    return a.replace("\r\n", "\n").strip() == b.strip()


def to_recipe(form: dict, recipe: Recipe) -> tuple[RecipeIn | None, list[str]]:
    """Returns the new content, or messages about what to correct."""
    before = from_recipe(recipe)
    # Text that was not touched keeps its exact structure, however an agent wrote it.
    ingredients, steps = recipe.ingredients, recipe.steps
    if not _same_text(form["ingredients"], before["ingredients"]):
        ingredients = text_to_ingredients(form["ingredients"])
    if not _same_text(form["steps"], before["steps"]):
        steps = text_to_steps(form["steps"])
    try:
        data = RecipeIn(
            title=form["title"],
            description=form["description"].strip() or None,
            tags=form["tags"].split(","),
            time_minutes=form["time_minutes"].strip() or None,
            servings=form["servings"].strip() or None,
            ingredients=ingredients,
            steps=steps,
            source_url=form["source_url"].strip() or None,
            private=form["private"],
        )
    except ValidationError as error:
        fields = dict.fromkeys(str(e["loc"][0]) for e in error.errors())
        return None, [MESSAGES.get(field, "Zkontroluj vyplněné údaje.") for field in fields]
    return data, []
