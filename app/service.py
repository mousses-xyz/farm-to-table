"""Business logic: live lookup, snapshot persistence, sorting, and refresh."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from typing import Any

from . import config, costco, db, matching, parse, safeway
from . import size as size_math
from .sorting import sort_items
from .timeutil import iso, utcnow

MAX_ITEMS = 250

RETAILERS = {
    "safeway": safeway,
    "costco": costco,
}


def resolve_retailer(retailer: str | None = None):
    key = (retailer or "safeway").strip().casefold()
    provider = RETAILERS.get(key)
    if provider is None:
        raise ValueError(
            f"Unknown retailer '{retailer}'. Choose one of: "
            + ", ".join(sorted(RETAILERS))
        )
    return key, provider


def list_retailers() -> list[dict[str, Any]]:
    return [
        {
            "id": "safeway",
            "name": "Safeway",
            "configured": bool(config.SAFEWAY_STORE_URL),
        },
        {
            "id": "costco",
            "name": "Costco",
            "configured": bool(config.COSTCO_ZIP or config.COSTCO_WAREHOUSE_ID),
        },
    ]


def cache_key(store_id: str, ingredient: str, retailer: str = "safeway") -> str:
    base = f"{store_id}:{parse.ingredient_key(ingredient)}"
    if (retailer or "safeway").casefold() == "safeway":
        return base
    return f"{retailer.casefold()}:{base}"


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
        "retailer": row.get("retailer") or "safeway",
        "in_store": row.get("in_store"),
        "online_only": row.get("online_only"),
        "warehouse_only": row.get("warehouse_only"),
        "channel": row.get("channel"),
        "product_url": row.get("product_url"),
        "category": row.get("category"),
    }
    if row.get("note"):
        result["note"] = row.get("note")
    return result


def _live_row(
    ingredient: str, store: dict[str, Any], retailer: str = "safeway"
) -> dict[str, Any]:
    if retailer == "costco":
        row = costco.lookup(ingredient, store)
    else:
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

    row["cache_key"] = cache_key(store["store_id"], ingredient, retailer)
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
        "retailer": None,
        "in_store": None,
        "online_only": None,
        "warehouse_only": None,
        "channel": None,
        "product_url": None,
        "category": None,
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


def lookup_text(text: str, retailer: str | None = None) -> dict[str, Any]:
    """Fetch every ingredient live, then record the latest snapshot in DuckDB.

    The database is an audit/recency record, not a read-through cache: cached
    product rows are never used to answer a lookup. Each successful fetch
    replaces the row and bumps its `cached_at` timestamp.
    """
    retailer_key, provider = resolve_retailer(retailer)
    ingredients = parse.parse_text(text)
    if not ingredients:
        return {
            "items": [],
            "summary": _summarize([], utcnow(), cache_hits=0, live_fetches=0),
            "retailer": retailer_key,
        }
    if len(ingredients) > MAX_ITEMS:
        raise ValueError(f"Too many ingredients ({len(ingredients)}). The limit is {MAX_ITEMS}.")

    store = provider.resolve_store()

    now = utcnow()
    results: list[dict[str, Any]] = []
    live_fetches = 0

    delay = (
        config.COSTCO_REQUEST_DELAY_SECONDS
        if retailer_key == "costco"
        else config.REQUEST_DELAY_SECONDS
    )
    for index, ingredient in enumerate(ingredients):
        if index and delay:
            time.sleep(delay)

        try:
            row = _live_row(ingredient, store, retailer_key)
            db.upsert(row)
            result = _row_to_result(row, now)
            result["source"] = "live"
            live_fetches += 1
            results.append(result)
        except (safeway.SafewayError, costco.CostcoError) as exc:
            error = _error_result(ingredient, str(exc))
            error["retailer"] = retailer_key
            results.append(error)

    results = sort_items(results)
    return {
        "items": results,
        "summary": _summarize(
            results, now, cache_hits=0, live_fetches=live_fetches
        ),
        "store": store,
        "retailer": retailer_key,
    }


def refresh_stale(
    ttl_days: int | None = None, retailer: str | None = None
) -> dict[str, Any]:
    """Refresh every cached row older than the TTL by querying live."""
    retailer_key, provider = resolve_retailer(retailer)
    ttl = ttl_days if ttl_days is not None else config.CACHE_TTL_DAYS
    store = provider.resolve_store()
    rows = db.stale_rows(store["store_id"], ttl, retailer_key)

    refreshed: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    now = utcnow()

    delay = (
        config.COSTCO_REQUEST_DELAY_SECONDS
        if retailer_key == "costco"
        else config.REQUEST_DELAY_SECONDS
    )
    for index, old_row in enumerate(rows):
        if index and delay:
            time.sleep(delay)

        ingredient = old_row["ingredient"]
        try:
            new_row = _live_row(ingredient, store, retailer_key)
            # Reuse the original key in case formatting changed.
            new_row["cache_key"] = old_row["cache_key"]
            db.upsert(new_row)
            result = _row_to_result(new_row, now)
            result["source"] = "live"
            refreshed.append(result)
        except (safeway.SafewayError, costco.CostcoError) as exc:
            errors.append({"ingredient": ingredient, "error": str(exc)})

    refreshed = sort_items(refreshed)
    current_stats = db.stats(store["store_id"], ttl, retailer_key)

    return {
        "checked": len(rows),
        "refreshed": len(refreshed),
        "failed": len(errors),
        "ttl_days": ttl,
        "items": refreshed,
        "errors": errors,
        "store": store,
        "retailer": retailer_key,
        "stats": {
            "total": current_stats["total"],
            "stale": current_stats["stale"],
            "oldest_cached_at": iso(current_stats["oldest_cached_at"]),
            "newest_cached_at": iso(current_stats["newest_cached_at"]),
        },
        "as_of": iso(now),
    }


def cache_stats(retailer: str | None = None) -> dict[str, Any]:
    retailer_key, provider = resolve_retailer(retailer)
    store = provider.resolve_store()
    current = db.stats(
        store["store_id"], config.CACHE_TTL_DAYS, retailer_key
    )
    result = {
        "store": store,
        "retailer": retailer_key,
        "ttl_days": config.CACHE_TTL_DAYS,
        "total": current["total"],
        "stale": current["stale"],
        "oldest_cached_at": iso(current["oldest_cached_at"]),
        "newest_cached_at": iso(current["newest_cached_at"]),
        "db_path": str(config.DB_PATH),
    }
    if retailer_key == "costco":
        catalog = db.costco_catalog_stats()
        result["catalog_products"] = catalog["count"]
        result["catalog_indexed_at"] = iso(catalog["indexed_at"])
    return result


STORE_COLUMNS = ("safeway", "costco_warehouse", "costco_online")


def _option_sort_key(option: dict[str, Any]) -> tuple:
    unit_price = option.get("price_per_unit")
    price = option.get("price")
    name = (option.get("product_name") or "").casefold()
    return (
        1 if unit_price is None else 0,
        float(unit_price) if isinstance(unit_price, (int, float)) else float("inf"),
        1 if price is None else 0,
        float(price) if isinstance(price, (int, float)) else float("inf"),
        name,
    )


def _cheapest_option(options: list[dict[str, Any]]) -> dict[str, Any] | None:
    available = [option for option in options if option.get("in_stock") is not False]
    pool = available or options
    if not pool:
        return None
    return min(pool, key=_option_sort_key)


def _normalize_compare_option(
    option: dict[str, Any], retailer: str, store_label: str
) -> dict[str, Any]:
    normalized = dict(option)
    normalized["retailer"] = normalized.get("retailer") or retailer
    normalized["store_location_label"] = store_label
    if normalized["retailer"] == "safeway":
        normalized.setdefault("in_store", True)
        normalized.setdefault("online_only", False)
        normalized.setdefault("warehouse_only", False)
        normalized.setdefault("channel", "store")
        normalized["store_label"] = "Safeway"
        normalized["store_key"] = "safeway"
    else:
        online_only = bool(normalized.get("online_only"))
        normalized["online_only"] = online_only
        normalized.setdefault("in_store", not online_only)
        normalized.setdefault("warehouse_only", False)
        normalized.setdefault(
            "channel", "online" if online_only else "warehouse"
        )
        normalized["store_label"] = (
            "Costco online" if online_only else "Costco warehouse"
        )
        normalized["store_key"] = (
            "costco_online" if online_only else "costco_warehouse"
        )
    return normalized


def _compare_key(option: dict[str, Any]) -> tuple[str, str]:
    pid = option.get("pid")
    if pid is not None and str(pid).strip():
        return option["retailer"], str(pid)
    name = " ".join(
        (option.get("product_name") or "").casefold().split()
    )
    return option["retailer"], name


def _option_relevant(ingredient: str, option: dict[str, Any]) -> bool:
    terms = matching.synonym_terms(ingredient)
    tokens = set(matching.name_tokens(option.get("product_name") or ""))
    return any(matching.token_variants(term) & tokens for term in terms)


def _option_coverage(ingredient: str, option: dict[str, Any]) -> float:
    terms = matching.synonym_terms(ingredient)
    if not terms:
        return 0.0
    tokens = set(matching.name_tokens(option.get("product_name") or ""))
    matched = [
        term
        for term in terms
        if matching.token_variants(term) & tokens
    ]
    return len(matched) / len(terms)


def _best_sort_key(option: dict[str, Any]) -> tuple:
    coverage = float(option.get("match_coverage") or 0.0)
    unit_price = option.get("price_per_unit")
    price = option.get("price")
    return (
        -coverage,
        1 if unit_price is None else 0,
        float(unit_price)
        if isinstance(unit_price, (int, float))
        else float("inf"),
        1 if price is None else 0,
        float(price) if isinstance(price, (int, float)) else float("inf"),
    )


def compare_stores(
    text: str, retailers: list[str] | None = None
) -> dict[str, Any]:
    """Fetch the list live from every configured retailer and merge by item.

    The shopping list itself remains a list of ingredients; this comparison
    tells the UI what each store would charge for the same ingredient.
    """
    ingredients = parse.parse_text(text)
    if not ingredients:
        raise ValueError("Paste at least one ingredient to compare.")

    configured = [
        retailer
        for retailer in list_retailers()
        if retailer["configured"]
    ]
    if retailers:
        requested = {
            str(retailer).strip().casefold()
            for retailer in retailers
            if str(retailer).strip()
        }
        configured = [
            retailer for retailer in configured if retailer["id"] in requested
        ]
    if not configured:
        raise ValueError("No configured retailers to compare.")

    names = [retailer["id"] for retailer in configured]
    results: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}

    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        futures = {
            pool.submit(lookup_text, text, retailer): retailer
            for retailer in names
        }
        for future in as_completed(futures):
            retailer = futures[future]
            try:
                results[retailer] = future.result()
            except Exception as exc:  # pragma: no cover - defensive
                errors[retailer] = str(exc)

    entries: dict[str, dict[str, Any]] = {}
    for ingredient in ingredients:
        key = parse.ingredient_key(ingredient)
        entries[key] = {
            "ingredient": ingredient,
            "options": [],
            "seen": set(),
        }

    for retailer, data in results.items():
        store = data.get("store") or {}
        store_label = store.get("label") or (
            "Safeway" if retailer == "safeway" else "Costco"
        )
        for item in data.get("items") or []:
            key = parse.ingredient_key(item.get("ingredient") or "")
            entry = entries.get(key)
            if entry is None:
                entry = {
                    "ingredient": item.get("ingredient"),
                    "options": [],
                    "seen": set(),
                }
                entries[key] = entry

            candidates: list[tuple[dict[str, Any], bool]] = []
            if item.get("status") == "found":
                candidates.append((item, True))
            candidates.extend(
                (candidate, False)
                for candidate in (item.get("alternatives") or [])
            )

            for candidate, is_primary in candidates:
                if not isinstance(candidate, dict):
                    continue
                # Safeway returns a broad search result set. Keep its chosen
                # match, but only keep alternatives that actually share a
                # meaningful term with the ingredient.
                if (
                    retailer == "safeway"
                    and not is_primary
                    and not _option_relevant(entry["ingredient"], candidate)
                ):
                    continue
                option = _normalize_compare_option(
                    candidate, retailer, store_label
                )
                option["match_coverage"] = round(
                    _option_coverage(entry["ingredient"], option), 2
                )
                option["exact_match"] = option["match_coverage"] >= 0.999
                option_key = _compare_key(option)
                if option_key in entry["seen"]:
                    continue
                entry["seen"].add(option_key)
                entry["options"].append(option)

    items: list[dict[str, Any]] = []
    for entry in entries.values():
        options = sorted(entry["options"], key=_option_sort_key)
        by_store = {
            column: _cheapest_option(
                [
                    option
                    for option in options
                    if option.get("store_key") == column
                ]
            )
            for column in STORE_COLUMNS
        }
        store_picks = [
            by_store[column]
            for column in STORE_COLUMNS
            if by_store[column] is not None
        ]
        best = min(store_picks, key=_best_sort_key) if store_picks else None
        items.append(
            {
                "ingredient": entry["ingredient"],
                "options": options,
                "stores": by_store,
                "best": best,
            }
        )

    items.sort(key=lambda item: (item.get("ingredient") or "").casefold())

    retailer_info = []
    for retailer in list_retailers():
        if retailer["id"] not in {entry["id"] for entry in configured}:
            retailer_info.append({**retailer, "label": retailer["name"], "error": None})
            continue
        data = results.get(retailer["id"]) or {}
        store = data.get("store") or {}
        retailer_info.append(
            {
                **retailer,
                "label": store.get("label") or retailer["name"],
                "error": errors.get(retailer["id"]),
            }
        )

    store_totals = {}
    for column in STORE_COLUMNS:
        total = 0.0
        for item in items:
            option = item["stores"].get(column)
            price = option.get("price") if option else None
            if isinstance(price, (int, float)):
                total += float(price)
        store_totals[column] = total

    cheapest_total = 0.0
    found = 0
    for item in items:
        best = item.get("best")
        if best:
            found += 1
            price = best.get("price")
            if isinstance(price, (int, float)):
                cheapest_total += float(price)

    return {
        "items": items,
        "retailers": retailer_info,
        "summary": {
            "total": len(items),
            "found": found,
            "cheapest_total": cheapest_total,
            "store_totals": store_totals,
            "as_of": iso(utcnow()),
        },
    }
