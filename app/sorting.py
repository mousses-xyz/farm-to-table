"""Aisle ordering helpers.

Safeway returns physical locations such as "Aisle 16", "Produce", "Bakery",
"Deli", or "Meat & Seafood". Numbered aisles sort numerically. Named
perimeter departments sort first in LOCATION_ORDER, then unknown locations
sort last alphabetically.
"""

from __future__ import annotations

import re

from . import config

_AISLE_RE = re.compile(r"^\s*aisle\s*#?\s*(\d+)\s*([a-zA-Z]?)", re.IGNORECASE)


def location_sort_key(location: str | None) -> tuple[int, int, str]:
    """Return a sortable key for a physical store location."""
    label = (location or "Unknown").strip() or "Unknown"

    match = _AISLE_RE.match(label)
    if match:
        return (1, int(match.group(1)), match.group(2).casefold())

    rank = config.NAMED_LOCATION_RANK.get(label.casefold())
    if rank is not None:
        return (0, rank, "")

    return (2, 0, label.casefold())


def item_sort_key(item: dict) -> tuple:
    """Sort by aisle/location, then by ingredient name."""
    location = item.get("aisle") or item.get("department") or "Unknown"
    return (
        location_sort_key(location),
        (item.get("ingredient") or "").casefold(),
    )


def sort_items(items: list[dict]) -> list[dict]:
    return sorted(items, key=item_sort_key)
