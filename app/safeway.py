"""Safeway store resolution and product search.

Safeway (an Albertsons banner) exposes a browser-facing search endpoint that
returns store-scoped product data, including the physical aisle name/location.
The endpoint is undocumented, so network failures are surfaced as
SafewayError and the caller decides whether to fall back to cached data.
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from . import config
from . import size as size_math

SEARCH_ENDPOINT = "https://www.safeway.com/abs/pub/xapi/search/substitute"

_store_lock = threading.Lock()
_store_cache: dict[str, Any] | None = None


class SafewayError(RuntimeError):
    """Raised when Safeway cannot be reached or returns unusable data."""


# Words that add noise to a product search but do not change what is wanted.
_UNIT_WORDS = {
    "bag",
    "bags",
    "bottle",
    "bottles",
    "box",
    "boxes",
    "bunch",
    "bunches",
    "can",
    "cans",
    "clove",
    "cloves",
    "cup",
    "cups",
    "dash",
    "dashes",
    "gallon",
    "gallons",
    "gram",
    "grams",
    "head",
    "heads",
    "jar",
    "jars",
    "kg",
    "kilogram",
    "kilograms",
    "l",
    "lb",
    "lbs",
    "liter",
    "liters",
    "milliliter",
    "milliliters",
    "ml",
    "ounce",
    "ounces",
    "oz",
    "package",
    "packages",
    "pint",
    "pints",
    "pkg",
    "pound",
    "pounds",
    "quart",
    "quarts",
    "slice",
    "slices",
    "sprig",
    "sprigs",
    "stick",
    "sticks",
    "tablespoon",
    "tablespoons",
    "teaspoon",
    "teaspoons",
    "tbsp",
    "tsp",
}

_FILLER_WORDS = {
    "a",
    "about",
    "an",
    "and",
    "chopped",
    "cooked",
    "crushed",
    "cubed",
    "diced",
    "finely",
    "for",
    "freshly",
    "grated",
    "large",
    "medium",
    "minced",
    "more",
    "of",
    "optional",
    "or",
    "plus",
    "raw",
    "ripe",
    "roughly",
    "shredded",
    "sliced",
    "small",
    "the",
    "thinly",
    "to",
    "taste",
    "whole",
    "with",
    "without",
}


def _request_headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "User-Agent": config.SAFEWAY_USER_AGENT,
        "Referer": f"https://www.{config.SAFEWAY_BANNER}.com/shop/search-results.html",
        "Ocp-Apim-Subscription-Key": config.SAFEWAY_SUBSCRIPTION_KEY,
        "x-swy-banner": config.SAFEWAY_BANNER,
        "x-swy-client-id": "web-portal",
    }


def _get_text(url: str, headers: dict[str, str], timeout: float = 20.0) -> str:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise SafewayError(f"HTTP {exc.code} from Safeway: {body[:200]}") from exc
    except urllib.error.URLError as exc:
        raise SafewayError(f"Could not reach Safeway: {exc.reason}") from exc
    except TimeoutError as exc:
        raise SafewayError("Safeway request timed out") from exc


def _get_json(url: str, headers: dict[str, str], timeout: float = 25.0) -> Any:
    text = _get_text(url, headers, timeout)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise SafewayError("Safeway returned invalid JSON") from exc


def _parse_store_metadata(page: str, url: str) -> dict[str, Any]:
    path = urllib.parse.urlparse(url).path
    city = None
    state = None
    location_match = re.search(r"/safeway/([a-z]{2})/([^/]+)/", path, re.IGNORECASE)
    if location_match:
        state = location_match.group(1).upper()
        city = location_match.group(2).replace("-", " ").title()

    address = None
    description_match = re.search(
        r'<meta[^>]+(?:property|name)=["\']og:description["\'][^>]+content=["\']([^"\']*)',
        page,
        re.IGNORECASE,
    )
    if description_match:
        description = html.unescape(description_match.group(1))
        located_match = re.search(r"located at (.+?) where", description, re.IGNORECASE)
        if located_match:
            address = located_match.group(1).strip()

    return {"address": address, "city": city, "state": state}


def resolve_store(force: bool = False) -> dict[str, Any]:
    """Resolve the configured local Safeway page into a store descriptor."""
    global _store_cache

    with _store_lock:
        if _store_cache is not None and not force:
            return dict(_store_cache)

        if not config.SAFEWAY_STORE_URL:
            raise SafewayError(
                "SAFEWAY_STORE_URL is not set. Add your local Safeway store page "
                "URL to .env (see .env.example)."
            )

        page = ""
        try:
            page = _get_text(
                config.SAFEWAY_STORE_URL,
                headers={
                    "Accept": "text/html,application/xhtml+xml",
                    "User-Agent": config.SAFEWAY_USER_AGENT,
                },
            )
        except SafewayError as exc:
            if not config.SAFEWAY_STORE_ID:
                raise SafewayError(
                    f"Could not load the Safeway store page: {exc}"
                ) from exc

        store_id = config.SAFEWAY_STORE_ID
        if not store_id and page:
            match = re.search(r"storeId\s*=\s*['\"]?(\d+)", page)
            if match:
                store_id = match.group(1)

        if not store_id:
            raise SafewayError(
                "Could not determine the Safeway store id from SAFEWAY_STORE_URL. "
                "Set SAFEWAY_STORE_ID in .env as a fallback."
            )

        meta = _parse_store_metadata(page, config.SAFEWAY_STORE_URL) if page else {
            "address": None,
            "city": None,
            "state": None,
        }

        if meta["address"] and meta["city"] and meta["state"]:
            label = f"Safeway — {meta['address']}, {meta['city']}, {meta['state']}"
        elif meta["city"] and meta["state"]:
            label = f"Safeway — {meta['city']}, {meta['state']}"
        else:
            label = "Safeway"

        _store_cache = {
            "store_id": str(store_id),
            "banner": config.SAFEWAY_BANNER,
            "name": "Safeway",
            "address": meta["address"],
            "city": meta["city"],
            "state": meta["state"],
            "url": config.SAFEWAY_STORE_URL,
            "label": label,
        }
        return dict(_store_cache)


def _search_terms(ingredient: str) -> list[str]:
    raw = re.findall(r"[a-z0-9]+", (ingredient or "").casefold())
    terms = [
        token
        for token in raw
        if not token.isdigit()
        and token not in _UNIT_WORDS
        and token not in _FILLER_WORDS
        and len(token) > 1
    ]
    return terms or raw or [(ingredient or "").strip().casefold()]


def build_query(ingredient: str) -> str:
    terms = _search_terms(ingredient)
    return " ".join(terms).strip() or (ingredient or "").strip()


def _token_variants(token: str) -> set[str]:
    variants = {token}
    if token.endswith("ies") and len(token) > 4:
        variants.add(token[:-3] + "y")
    if token.endswith("ves") and len(token) > 4:
        variants.add(token[:-3] + "f")
        variants.add(token[:-3] + "fe")
    if token.endswith("es") and len(token) > 3:
        variants.add(token[:-2])
    if token.endswith("s") and len(token) > 3:
        variants.add(token[:-1])
    return variants


def _expanded_tokens(tokens: set[str]) -> set[str]:
    expanded = set(tokens)
    for token in tokens:
        expanded |= _token_variants(token)
    return expanded


def choose_best(docs: list[dict[str, Any]], ingredient: str) -> dict[str, Any] | None:
    """Pick the most plausible in-store product for an ingredient.

    Search rank is trusted most, with a small bonus for in-stock items. A
    result must share at least one meaningful token with the ingredient so a
    nonsense query does not silently resolve to unrelated products.
    """
    terms = _search_terms(ingredient)
    if not terms or not docs:
        return None

    best_doc = None
    best_score = float("-inf")

    for index, doc in enumerate(docs):
        name = (doc.get("name") or "").casefold()
        name_tokens = _expanded_tokens(set(re.findall(r"[a-z0-9]+", name)))

        matched = [term for term in terms if _token_variants(term) & name_tokens]
        if not matched:
            continue

        coverage = len(matched) / len(terms)
        score = coverage * 100.0 + len(matched) * 15.0
        score += max(0, 10 - index) * 5.0
        if str(doc.get("inventoryAvailable")) == "1":
            score += 6.0
        if doc.get("aisleLocation"):
            score += 3.0
        if doc.get("departmentName"):
            score += 1.0

        if score > best_score:
            best_score = score
            best_doc = doc

    return best_doc


def search_products(query: str, store_id: str, rows: int | None = None) -> dict[str, Any]:
    """Query Safeway's store-scoped product search."""
    params = {
        "request-id": str(time.time_ns()),
        "url": f"https://www.{config.SAFEWAY_BANNER}.com",
        "pageurl": f"https://www.{config.SAFEWAY_BANNER}.com",
        "pagename": "search",
        "rows": str(rows or config.SEARCH_ROWS),
        "start": "0",
        "search-type": "keyword",
        "storeid": str(store_id),
        "featured": "true",
        "search-uid": "",
        "q": query,
        "channel": config.SAFEWAY_CHANNEL,
        "banner": config.SAFEWAY_BANNER,
    }
    url = f"{SEARCH_ENDPOINT}?{urllib.parse.urlencode(params)}"
    payload = _get_json(url, _request_headers())

    response = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(response, dict):
        raise SafewayError("Safeway returned an unexpected search response")

    return response


def _fallback_label(doc: dict[str, Any]) -> str | None:
    labels = doc.get("labels")
    if isinstance(labels, list):
        for label in labels:
            if not isinstance(label, dict):
                continue
            value = label.get("labelName")
            if not value:
                continue
            lowered = str(value).strip().lower()
            if lowered == "snap" or lowered.startswith("more sizes"):
                continue
            return str(value)
    return None


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _product_size_fields(
    doc: dict[str, Any],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    size_info = size_math.size_from_doc(doc)
    unit_price = size_math.price_per_unit_from_doc(doc, size_info)
    size_label = (size_info or {}).get("label") or _fallback_label(doc)
    return size_info, unit_price, size_label


def product_option(doc: dict[str, Any]) -> dict[str, Any]:
    """A compact, comparable view of one Safeway search result."""
    aisle_name_raw = doc.get("aisleName") or ""
    aisle_name = aisle_name_raw.split("|", 1)[0].strip() or None
    size_info, unit_price, size_label = _product_size_fields(doc)

    return {
        "pid": doc.get("pid") or doc.get("id"),
        "upc": doc.get("upc"),
        "product_name": doc.get("name"),
        "department": doc.get("departmentName"),
        "aisle": doc.get("aisleLocation"),
        "aisle_name": aisle_name,
        "shelf_name": doc.get("shelfName"),
        "price": _as_float(doc.get("price")),
        "size": size_label,
        "size_quantity": (size_info or {}).get("quantity"),
        "size_unit": (size_info or {}).get("unit"),
        "price_per_unit": (unit_price or {}).get("value"),
        "price_per_unit_label": (unit_price or {}).get("label"),
        "price_per_unit_display": size_math.format_unit_price(
            (unit_price or {}).get("value"),
            (unit_price or {}).get("label"),
        ),
        "in_stock": str(doc.get("inventoryAvailable")) == "1",
        "image_url": doc.get("imageUrl"),
        "retailer": "safeway",
    }


def build_alternatives(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn the store's search results into price-comparable alternatives.

    Everything Safeway returned is kept. Products without a computable unit
    price sort last, then by total price and name.
    """
    options = [
        product_option(doc)
        for doc in docs
        if isinstance(doc, dict) and doc.get("name")
    ]

    def sort_key(option: dict[str, Any]):
        unit_price = option.get("price_per_unit")
        price = option.get("price")
        name = (option.get("product_name") or "").casefold()
        if unit_price is None:
            return (
                1,
                float("inf"),
                price if price is not None else float("inf"),
                name,
            )
        return (0, unit_price, price if price is not None else float("inf"), name)

    return sorted(options, key=sort_key)


def to_row(
    doc: dict[str, Any],
    ingredient: str,
    query: str,
    store: dict[str, Any],
    cached_at: datetime,
    alternatives: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    aisle_name_raw = doc.get("aisleName") or ""
    aisle_name = aisle_name_raw.split("|", 1)[0].strip() or None

    size_info, unit_price, size_label = _product_size_fields(doc)

    return {
        "ingredient": ingredient,
        "query": query,
        "status": "found",
        "product_name": doc.get("name"),
        "pid": doc.get("pid") or doc.get("id"),
        "upc": doc.get("upc"),
        "department": doc.get("departmentName"),
        "aisle": doc.get("aisleLocation"),
        "aisle_name": aisle_name,
        "shelf_name": doc.get("shelfName"),
        "price": _as_float(doc.get("price")),
        "size": size_label,
        "size_quantity": (size_info or {}).get("quantity"),
        "size_unit": (size_info or {}).get("unit"),
        "price_per_unit": (unit_price or {}).get("value"),
        "price_per_unit_label": (unit_price or {}).get("label"),
        "alternatives": json.dumps(
            alternatives or [], ensure_ascii=False, separators=(",", ":")
        ),
        "in_stock": str(doc.get("inventoryAvailable")) == "1",
        "image_url": doc.get("imageUrl"),
        "store_id": str(store["store_id"]),
        "store_url": store.get("url"),
        "cached_at": cached_at,
        "retailer": "safeway",
    }


def not_found_row(
    ingredient: str,
    query: str,
    store: dict[str, Any],
    cached_at: datetime,
) -> dict[str, Any]:
    return {
        "ingredient": ingredient,
        "query": query,
        "status": "not_found",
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
        "alternatives": "[]",
        "in_stock": None,
        "image_url": None,
        "store_id": str(store["store_id"]),
        "store_url": store.get("url"),
        "cached_at": cached_at,
        "retailer": "safeway",
    }
