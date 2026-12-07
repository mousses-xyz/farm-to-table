"""Ingredient text parsing.

This is a direct port of Text2Shop's `parseText` so pasted lists behave the
same way: blank lines are ignored, common list prefixes are stripped, comma
separated lines are split, and duplicate items are removed case-insensitively.
"""

from __future__ import annotations

import re

_LINE_SPLIT = re.compile(r"[\n\r]+")
_NUMBER_PREFIX = re.compile(r"^[\d]+[.):\-]\s*")
_BULLET_PREFIX = re.compile(r"^[-*•●○◦▪▸►]\s*")
_CHECKBOX_PREFIX = re.compile(r"^\[\s*[xX]?\s*\]\s*")
_DECIMAL_PREFIX = re.compile(r"^\d+[xX]?\s")


def parse_text(input_text: str) -> list[str]:
    """Turn semi-formatted text into an ordered, de-duplicated item list."""
    items: list[str] = []

    for raw_line in _LINE_SPLIT.split(input_text or ""):
        line = raw_line.strip()
        if not line:
            continue

        line = _NUMBER_PREFIX.sub("", line)
        line = _BULLET_PREFIX.sub("", line)
        line = _CHECKBOX_PREFIX.sub("", line)
        line = line.strip()
        if not line:
            continue

        if "," in line and not _DECIMAL_PREFIX.match(line):
            parts = [part.strip() for part in line.split(",")]
            parts = [part for part in parts if part]
            if len(parts) > 1:
                items.extend(parts)
                continue

        items.append(line)

    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def ingredient_key(name: str) -> str:
    """Stable key for cache lookups."""
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()
