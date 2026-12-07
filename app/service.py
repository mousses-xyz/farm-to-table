"""Business logic: lookup, cache, sort, and refresh."""

from __future__ import annotations

import json
import time
from datetime import timedelta
from typing import Any

from . import config, db, parse, safeway
from . import size as size_math
from .sorting import sort_items
from .timeutil import iso, utcnow

MAX_ITEMS = 250


def cache_key(store_id: str, ingredient: str) -> str:
    return f"{store_id}:{parse.ingredient_key(ingredient)}"


def _alternatives(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _row_to_result(row: dict[str, Any], now) -> dict[str, Any]:
    cached_at = row.get("cached_at")
    age_days = None
    stale = False
    if cached_at is not None:
        age_days = max(0, (now - cached_at).days)
        stale = cached_at < now - timedelta(days=config.CACHE_TTL_DAYS)

    price = row.get("price")
    size_quantity = row.get("size_quantity")
    size_unit = row.get("size_unit")
    price_per_unit = row.get("price_per_unit")
    price_per_unit_label = row.get("price_per_unit_label")

    # Older cache rows do not have the structured size fields. Recover a unit
    # price from the stored size text when possible.
    if price_per_unit is None and price is not None:
        calculated = None
        if size_quantity is not None and size_unit:
            calculated = size_math.unit_price(price, size_quantity, size_unit)
        elif row.get("size"):
            parsed = size_math.parse_size_text(row.get("size"))
            if parsed is not None:
                calculated = size_math.unit_price(
                    price, parsed.get("quantity"), parsed.get("unit")
                )
        if calculated is not None:
            price_per_unit = calculated["value"]
            price_per_unit_label = calculated["label"]

    result = {
        "ingredient": row.get("ingredient"),
        "status": row.get("status"),
        "product_name": row.get("product_name"),
        "pid": row.get("pid"),
        "upc": row.get("upc"),
        "department": row.get("department"),
        "aisle": row.get("aisle"),
        "aisle_name": row.get("aisle_name"),
        "shelf_name": row.get("shelf_name"),
        "price": price,
        "size": row.get("size"),
        "size_quantity": size_quantity,
        "size_unit": size_unit,
        "price_per_unit": price_per_unit,
        "price_per_unit_label": price_per_unit_label,
        "price_per_unit_display": size_math.format_unit_price(
            price_per_unit, price_per_unit_label
        ),
        "alternatives": _alternatives(row.get("alternatives")),
        "in_stock": row.get("in_stock"),
        "image_url": row.get("image_url"),
        "cached_at": iso(cached_at),
        "age_days": age_days,
        "stale": stale,
        "source": "cache",
    }
    return result


def _live_row(ingredient: str, store: dict[str, Any]) -> dict[str, Any]:
    query = safeway.build_query(ingredient)
    response = safeway.search_products(query, store["store_id"])
    docs = response.get("docs") or []
    doc = safeway.choose_best(docs, ingredient)
    alternatives = safeway.build_alternatives(docs)
    now = utcnow()

    if doc is None:
        row = safeway.not_found_row(ingredient, query, store, now)
    else:
        row = safeway.to_row(
            doc, ingredient, query, store, now, alternatives=alternatives
        )

    row["cache_key"] = cache_key(store["store_id"], ingredient)
    return row


def _error_result(ingredient: str, message: str) -> dict[str, Any]:
    return {
        "ingredient": ingredient,
        "status": "error",
        "error": message,
        "product_name": None,
        "pid": None,
        "upc": None,
        "department": None,
        "aisle": None,
        "aisle_name": None,
        "shelf_name": None,
        "price": None,
        "size": None,
        "size_quantity": None,
        "size_unit": None,
        "price_per_unit": None,
        "price_per_unit_label": None,
        "price_per_unit_display": None,
        "alternatives": [],
        "in_stock": None,
        "image_url": None,
        "cached_at": None,
        "age_days": None,
        "stale": False,
        "source": "error",
    }


def _summarize(items: list[dict[str, Any]], now, *, cache_hits: int, live_fetches: int) -> dict[str, Any]:
    return {
        "total": len(items),
        "found": sum(1 for item in items if item["status"] == "found"),
        "not_found": sum(1 for item in items if item["status"] == "not_found"),
        "errors": sum(1 for item in items if item["status"] == "error"),
        "stale": sum(1 for item in items if item.get("stale")),
        "cache_hits": cache_hits,
        "live_fetches": live_fetches,
        "ttl_days": config.CACHE_TTL_DAYS,
        "as_of": iso(now),
    }


def lookup_text(text: str, force: bool = False) -> dict[str, Any]:
    """Parse ingredients, use fresh cache where possible, search missing ones."""
    ingredients = parse.parse_text(text)
    if not ingredients:
        return {
            "items": [],
            "summary": _summarize([], utcnow(), cache_hits=0, live_fetches=0),
        }
    if len(ingredients) > MAX_ITEMS:
        raise ValueError(f"Too many ingredients ({len(ingredients)}). The limit is {MAX_ITEMS}.")

    store = safeway.resolve_store()
    keys = [cache_key(store["store_id"], ingredient) for ingredient in ingredients]
    cached = {} if force else db.get_many(keys)

    now = utcnow()
    results: list[dict[str, Any]] = []
    cache_hits = 0
    live_fetches = 0

    for ingredient, key in zip(ingredients, keys):
        if key in cached:
            result = _row_to_result(cached[key], now)
            cache_hits += 1
            results.append(result)
            continue

        if live_fetches and config.REQUEST_DELAY_SECONDS:
            time.sleep(config.REQUEST_DELAY_SECONDS)

        try:
            row = _live_row(ingredient, store)
            db.upsert(row)
            result = _row_to_result(row, now)
            result["source"] = "live"
            live_fetches += 1
            results.append(result)
        except safeway.SafewayError as exc:
            results.append(_error_result(ingredient, str(exc)))

    results = sort_items(results)
    return {
        "items": results,
        "summary": _summarize(
            results, now, cache_hits=cache_hits, live_fetches=live_fetches
        ),
        "store": store,
    }


def refresh_stale(ttl_days: int | None = None) -> dict[str, Any]:
    """Refresh every cached row older than the TTL by querying Safeway live."""
    ttl = ttl_days if ttl_days is not None else config.CACHE_TTL_DAYS
    store = safeway.resolve_store()
    rows = db.stale_rows(store["store_id"], ttl)

    refreshed: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    now = utcnow()

    for index, old_row in enumerate(rows):
        if index and config.REQUEST_DELAY_SECONDS:
            time.sleep(config.REQUEST_DELAY_SECONDS)

        ingredient = old_row["ingredient"]
        try:
            new_row = _live_row(ingredient, store)
            # Reuse the original key in case formatting changed.
            new_row["cache_key"] = old_row["cache_key"]
            db.upsert(new_row)
            result = _row_to_result(new_row, now)
            result["source"] = "live"
            refreshed.append(result)
        except safeway.SafewayError as exc:
            errors.append({"ingredient": ingredient, "error": str(exc)})

    refreshed = sort_items(refreshed)
    current_stats = db.stats(store["store_id"], ttl)

    return {
        "checked": len(rows),
        "refreshed": len(refreshed),
        "failed": len(errors),
        "ttl_days": ttl,
        "items": refreshed,
        "errors": errors,
        "store": store,
        "stats": {
            "total": current_stats["total"],
            "stale": current_stats["stale"],
            "oldest_cached_at": iso(current_stats["oldest_cached_at"]),
            "newest_cached_at": iso(current_stats["newest_cached_at"]),
        },
        "as_of": iso(now),
    }


def cache_stats() -> dict[str, Any]:
    store = safeway.resolve_store()
    current = db.stats(store["store_id"], config.CACHE_TTL_DAYS)
    return {
        "store": store,
        "ttl_days": config.CACHE_TTL_DAYS,
        "total": current["total"],
        "stale": current["stale"],
        "oldest_cached_at": iso(current["oldest_cached_at"]),
        "newest_cached_at": iso(current["newest_cached_at"]),
        "db_path": str(config.DB_PATH),
    }
