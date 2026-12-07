"""Package-size normalisation and unit-price calculations.

Safeway product docs expose a mix of fields (`dispItemSizeQty`,
`unitOfMeasure`, `averageWeight`, `pricePer`, labels, and the product name).
This module turns that mess into a canonical quantity in ounces, fluid ounces,
or count, then computes a price per ounce / fluid ounce / count.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple


class UnitInfo(NamedTuple):
    category: str
    canonical: str
    factor: float
    display: str


_UNITS: dict[str, UnitInfo] = {
    # Weight -> canonical ounces
    "oz": UnitInfo("weight", "oz", 1.0, "oz"),
    "ounce": UnitInfo("weight", "oz", 1.0, "oz"),
    "ounces": UnitInfo("weight", "oz", 1.0, "oz"),
    "lb": UnitInfo("weight", "oz", 16.0, "lb"),
    "lbs": UnitInfo("weight", "oz", 16.0, "lb"),
    "pound": UnitInfo("weight", "oz", 16.0, "lb"),
    "pounds": UnitInfo("weight", "oz", 16.0, "lb"),
    "g": UnitInfo("weight", "oz", 0.03527396195, "g"),
    "gram": UnitInfo("weight", "oz", 0.03527396195, "g"),
    "grams": UnitInfo("weight", "oz", 0.03527396195, "g"),
    "kg": UnitInfo("weight", "oz", 35.27396195, "kg"),
    "kilogram": UnitInfo("weight", "oz", 35.27396195, "kg"),
    "kilograms": UnitInfo("weight", "oz", 35.27396195, "kg"),
    # Volume -> canonical fluid ounces
    "fl oz": UnitInfo("volume", "fl_oz", 1.0, "fl oz"),
    "floz": UnitInfo("volume", "fl_oz", 1.0, "fl oz"),
    "fz": UnitInfo("volume", "fl_oz", 1.0, "fl oz"),
    "fluid ounce": UnitInfo("volume", "fl_oz", 1.0, "fl oz"),
    "fluid ounces": UnitInfo("volume", "fl_oz", 1.0, "fl oz"),
    "gal": UnitInfo("volume", "fl_oz", 128.0, "gal"),
    "gallon": UnitInfo("volume", "fl_oz", 128.0, "gal"),
    "gallons": UnitInfo("volume", "fl_oz", 128.0, "gal"),
    "ga": UnitInfo("volume", "fl_oz", 128.0, "gal"),
    "qt": UnitInfo("volume", "fl_oz", 32.0, "qt"),
    "quart": UnitInfo("volume", "fl_oz", 32.0, "qt"),
    "quarts": UnitInfo("volume", "fl_oz", 32.0, "qt"),
    "pt": UnitInfo("volume", "fl_oz", 16.0, "pt"),
    "pint": UnitInfo("volume", "fl_oz", 16.0, "pt"),
    "pints": UnitInfo("volume", "fl_oz", 16.0, "pt"),
    "l": UnitInfo("volume", "fl_oz", 33.8140227, "L"),
    "liter": UnitInfo("volume", "fl_oz", 33.8140227, "L"),
    "liters": UnitInfo("volume", "fl_oz", 33.8140227, "L"),
    "litre": UnitInfo("volume", "fl_oz", 33.8140227, "L"),
    "litres": UnitInfo("volume", "fl_oz", 33.8140227, "L"),
    "ml": UnitInfo("volume", "fl_oz", 0.0338140227, "ml"),
    "milliliter": UnitInfo("volume", "fl_oz", 0.0338140227, "ml"),
    "milliliters": UnitInfo("volume", "fl_oz", 0.0338140227, "ml"),
    "millilitre": UnitInfo("volume", "fl_oz", 0.0338140227, "ml"),
    "millilitres": UnitInfo("volume", "fl_oz", 0.0338140227, "ml"),
    # Counts
    "ct": UnitInfo("count", "ct", 1.0, "ct"),
    "count": UnitInfo("count", "ct", 1.0, "ct"),
    "ea": UnitInfo("count", "ea", 1.0, "ea"),
    "each": UnitInfo("count", "ea", 1.0, "ea"),
    "dozen": UnitInfo("count", "ct", 12.0, "ct"),
    "doz": UnitInfo("count", "ct", 12.0, "ct"),
}

_UNIT_PATTERN = (
    r"(fl\.?\s*oz\.?|fluid\s+ounces?|ounces?|oz|pounds?|lbs?|lb|"
    r"gallons?|gal|ga|quarts?|qt|pints?|pt|liters?|litres?|l|"
    r"milliliters?|millilitres?|ml|kilograms?|kg|grams?|g|"
    r"count|ct|each|ea|dozen|doz)"
)

_MULTIPACK_RE = re.compile(
    rf"(?<![\d.])(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*{_UNIT_PATTERN}(?![a-z])",
    re.IGNORECASE,
)
_SINGLE_RE = re.compile(
    rf"(?<![\d.])(\d+(?:\.\d+)?)\s*{_UNIT_PATTERN}(?![a-z])",
    re.IGNORECASE,
)


def _unit_info(unit_text: str | None) -> UnitInfo | None:
    if not unit_text:
        return None
    key = re.sub(r"\s+", " ", unit_text.lower().replace(".", " ")).strip()
    return _UNITS.get(key)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def _positive(value: Any) -> float | None:
    number = _number(value)
    if number is None or number <= 0:
        return None
    return number


def _first_positive(values: Any) -> float | None:
    if isinstance(values, (list, tuple)):
        for value in values:
            number = _positive(value)
            if number is not None:
                return number
        return None
    return _positive(values)


def _format_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.4f}".rstrip("0").rstrip(".")


def _make_size(
    display_quantity: float,
    unit: UnitInfo,
    source: str,
) -> dict[str, Any]:
    canonical_quantity = display_quantity * unit.factor
    if unit.canonical == "ea":
        label = "each" if display_quantity == 1 else f"{_format_number(display_quantity)} ea"
    elif unit.canonical == "ct":
        label = f"{_format_number(display_quantity)} ct"
    else:
        label = f"{_format_number(display_quantity)} {unit.display}"

    return {
        "label": label,
        "quantity": canonical_quantity,
        "unit": unit.canonical,
        "category": unit.category,
        "display_unit": unit.display,
        "source": source,
    }


def _better_size(candidate: dict[str, Any], current: dict[str, Any] | None) -> bool:
    """Prefer weight/volume over counts, then the larger canonical quantity."""
    if current is None:
        return True
    priority = {"weight": 0, "volume": 0, "count": 1}
    candidate_priority = priority.get(candidate["category"], 2)
    current_priority = priority.get(current["category"], 2)
    if candidate_priority != current_priority:
        return candidate_priority < current_priority
    return candidate["quantity"] > current["quantity"]


def parse_size_text(value: str | None) -> dict[str, Any] | None:
    """Parse a size out of a label or product name."""
    if not value:
        return None

    text = re.sub(r"\s+", " ", value.strip())
    candidates: list[dict[str, Any]] = []

    for match in _MULTIPACK_RE.finditer(text):
        first = _number(match.group(1))
        second = _number(match.group(2))
        info = _unit_info(match.group(3))
        if first is None or second is None or info is None:
            continue
        # "12-12 fl oz" is a 12 pack of 12 fl oz. Treat ranges such as
        # "1-2 lb" as a single size instead of multiplying them.
        if first == second or (info.category != "weight" and first <= 12 <= second):
            candidates.append(_make_size(first * second, info, "text"))

    for match in _SINGLE_RE.finditer(text):
        quantity = _number(match.group(1))
        info = _unit_info(match.group(2))
        if quantity is None or info is None:
            continue
        candidates.append(_make_size(quantity, info, "text"))

    if not candidates and re.search(r"\beach\b", text, re.IGNORECASE):
        info = _unit_info("each")
        if info is not None:
            candidates.append(_make_size(1, info, "text"))

    best = None
    for candidate in candidates:
        if _better_size(candidate, best):
            best = candidate
    return best


def size_from_doc(doc: dict[str, Any]) -> dict[str, Any] | None:
    """Extract the best package size from a Safeway product document."""
    sell_by_weight = str(doc.get("sellByWeight") or "").upper()

    if sell_by_weight in {"W", "P"}:
        average_weight = _first_positive(doc.get("averageWeight"))
        unit = _unit_info(doc.get("unitOfMeasure") or doc.get("dispUnitOfMeasure"))
        if average_weight is not None and unit is not None and unit.category == "weight":
            return _make_size(average_weight, unit, "averageWeight")

    candidates: list[dict[str, Any]] = []

    # `dispItemSizeQty` is the total package size, including multipacks.
    quantity = _positive(doc.get("dispItemSizeQty"))
    unit = _unit_info(doc.get("dispUnitOfMeasure"))
    if quantity is not None and unit is not None:
        candidates.append(_make_size(quantity, unit, "dispItemSizeQty"))

    quantity = _positive(doc.get("itemSizeQty"))
    unit = _unit_info(doc.get("unitOfMeasure"))
    if quantity is not None and unit is not None:
        candidates.append(_make_size(quantity, unit, "itemSizeQty"))

    best_numeric = None
    for candidate in candidates:
        if _better_size(candidate, best_numeric):
            best_numeric = candidate

    # A surprising number of Safeway products report `1 EA` in the structured
    # fields while the real size ("7 Oz", "12 Count") is only in the name. Only
    # consult labels/name when there is no structured size, or when it is a
    # bare "each" count.
    if best_numeric is None or (
        best_numeric["category"] == "count" and best_numeric["quantity"] <= 1
    ):
        # Labels often include "SNAP", "More sizes", etc.; skip those.
        labels = doc.get("labels")
        if isinstance(labels, list):
            for label in labels:
                if not isinstance(label, dict):
                    continue
                for field in ("labelName", "accessibilityText"):
                    value = label.get(field)
                    if not value:
                        continue
                    lowered = value.strip().lower()
                    if lowered == "snap" or lowered.startswith("more sizes"):
                        continue
                    parsed = parse_size_text(value)
                    if parsed is not None:
                        parsed = dict(parsed)
                        parsed["source"] = "label"
                        candidates.append(parsed)

        parsed = parse_size_text(doc.get("name"))
        if parsed is not None:
            parsed = dict(parsed)
            parsed["source"] = "name"
            candidates.append(parsed)

    best = None
    for candidate in candidates:
        if _better_size(candidate, best):
            best = candidate
    return best


def unit_price(
    price: float | None,
    quantity: float | None,
    unit: str | None,
) -> dict[str, Any] | None:
    """Compute price per canonical unit (oz, fl oz, ct, ea)."""
    if price is None or quantity is None or quantity <= 0:
        return None

    labels = {
        "oz": "$/oz",
        "fl_oz": "$/fl oz",
        "ct": "$/ct",
        "ea": "$/ea",
    }
    label = labels.get(unit or "")
    if label is None:
        return None

    return {"value": price / quantity, "label": label, "unit": unit}


def price_per_unit_from_doc(
    doc: dict[str, Any],
    size_info: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Use our size math first, then fall back to Safeway's `pricePer`."""
    price = _number(doc.get("price"))

    calculated = None
    if price is not None and size_info is not None:
        calculated = unit_price(
            price, size_info.get("quantity"), size_info.get("unit")
        )

    fallback = None
    price_per = _number(doc.get("pricePer"))
    unit = _unit_info(doc.get("unitQuantity"))
    if price_per is not None and unit is not None:
        # `pricePer` is per one display unit (e.g. per lb, per dozen).
        fallback = unit_price(price_per, unit.factor, unit.canonical)

    # Some products are sold "each" but Safeway still publishes a per-ounce
    # price (deli meat, for example). Prefer the weight/volume price there so
    # comparisons are apples to apples.
    if (
        calculated is not None
        and fallback is not None
        and calculated["unit"] == "ea"
        and fallback["unit"] in {"oz", "fl_oz"}
    ):
        return fallback

    return calculated or fallback


def format_unit_price(value: float | None, label: str | None) -> str | None:
    if value is None or not label:
        return None
    decimals = 3 if value < 1 else 2
    suffix = label[1:] if label.startswith("$") else f"/{label}"
    return f"${value:.{decimals}f}{suffix}"
