"""Recipe storage and validation.

Recipes are intentionally simple: a name plus the same semi-formatted
ingredient text the shopping list accepts. The parsed ingredient names are
returned alongside the raw text so the UI can render a compact preview.
"""

from __future__ import annotations

import uuid
from typing import Any

from . import db, parse
from .timeutil import iso, utcnow

MAX_NAME_LENGTH = 120
MAX_INGREDIENTS_LENGTH = 50_000


class RecipeNotFound(Exception):
    """Raised when a recipe id does not exist."""


def _clean_payload(payload: Any) -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise ValueError("Recipe data is required.")

    name = str(payload.get("name") or "").strip()
    ingredients = str(payload.get("ingredients") or "").strip()

    if not name:
        raise ValueError("Recipe name is required.")
    if len(name) > MAX_NAME_LENGTH:
        raise ValueError(f"Recipe names must be {MAX_NAME_LENGTH} characters or fewer.")
    if not ingredients:
        raise ValueError("Add at least one ingredient.")
    if len(ingredients) > MAX_INGREDIENTS_LENGTH:
        raise ValueError("That ingredient list is too large.")

    if not _parsed_ingredients(ingredients):
        raise ValueError("Add at least one ingredient.")

    return name, ingredients


def _parsed_ingredients(ingredients: str) -> list[str]:
    return [
        item
        for item in parse.parse_text(ingredients)
        if any(character.isalnum() for character in item)
    ]


def serialize(row: dict[str, Any]) -> dict[str, Any]:
    ingredients = row.get("ingredients") or ""
    parsed = _parsed_ingredients(ingredients)
    return {
        "recipe_id": row.get("recipe_id"),
        "name": row.get("name"),
        "ingredients": ingredients,
        "parsed_ingredients": parsed,
        "ingredient_count": len(parsed),
        "created_at": iso(row.get("created_at")),
        "updated_at": iso(row.get("updated_at")),
    }


def list_recipes() -> list[dict[str, Any]]:
    return [serialize(row) for row in db.list_recipes()]


def create_recipe(payload: Any) -> dict[str, Any]:
    name, ingredients = _clean_payload(payload)
    now = utcnow()
    row = {
        "recipe_id": uuid.uuid4().hex,
        "name": name,
        "ingredients": ingredients,
        "created_at": now,
        "updated_at": now,
    }
    db.save_recipe(row)
    return serialize(row)


def update_recipe(recipe_id: str, payload: Any) -> dict[str, Any]:
    existing = db.get_recipe(recipe_id)
    if existing is None:
        raise RecipeNotFound(recipe_id)

    name, ingredients = _clean_payload(payload)
    row = {
        **existing,
        "name": name,
        "ingredients": ingredients,
        "updated_at": utcnow(),
    }
    db.save_recipe(row)
    return serialize(row)


def delete_recipe(recipe_id: str) -> None:
    if not db.delete_recipe(recipe_id):
        raise RecipeNotFound(recipe_id)
