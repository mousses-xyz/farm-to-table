"""Costco warehouse and Costco.com product lookup.

Costco has two very different product surfaces:

* **Same-Day** (``sameday.costco.com``, powered by Instacart) exposes the
  actual local warehouse assortment: fresh eggs, milk, produce, meat, and the
  rest of the in-store catalog, with local prices, stock, categories, and
  images.  Browsing as a guest is enough to query it.
* **Costco.com** exposes the online catalog through a public product GraphQL
  endpoint.  Its ``programTypes`` field is the reliable way to tell whether a
  product is carried in physical warehouses (``InWarehouse``) or is online
  only.

The app uses both.  Same-Day items are tagged as in-warehouse; Costco.com
items are tagged as in-warehouse, both, or online-only.  If Same-Day is not
configured or fails, the online catalog still works.
"""

from __future__ import annotations

import html
import http.cookiejar
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from typing import Any

from . import config, db
from . import matching
from . import size as size_math
from .timeutil import utcnow

SAME_DAY_GRAPHQL_URL = "https://sameday.costco.com/graphql"
WAREHOUSE_LOCATOR_URL = (
    "https://ecom-api.costco.com/core/warehouse-locator/v1/salesLocations.json"
)
PRODUCT_GRAPHQL_URL = (
    "https://ecom-api.costco.com/ebusiness/product/v1/products/graphql"
)
SITEMAP_INDEX_URL = "https://www.costco.com/sitemap_lw_index.xml"

WAREHOUSE_CLIENT_ID = "7c71124c-7bf1-44db-bc9d-498584cd66e5"
PRODUCT_CLIENT_ID = "4900eb1f-0c10-4bd9-99c3-c59e6c1ecebf"

# Public guest-session persisted-query hashes used by the Same-Day storefront.
SAME_DAY_GUEST_HASH = "60933aab54d6b3f2add1fec396506dae6ef9b6a1891effbdaf39db129e787446"
SAME_DAY_GEOLOCATION_HASH = (
    "bf8acabc0060950a92f3e0e82eea380ec755518c67949016470ef5d98b740bfb"
)
SAME_DAY_DEFAULT_SHOP_HASH = (
    "d389a8d33d63801f1ce5c4929fb181dd10c57b49c3a2dcb6a6baa44212e8e069"
)
SAME_DAY_SHOP_COLLECTION_HASH = (
    "f20693c3c551f0e0fbdcac9b2ca7aa6db50f9224a39967ba5ac767bb2b598f85"
)
SAME_DAY_SEARCH_HASH = (
    "2adda8d129e1ccd5dd989e6e6b1e81e64db470850b95a7f5018526ee16620855"
)
SAME_DAY_ITEMS_HASH = (
    "c508afc5ec327c479a58ec7c2b1137d421c99757a33a8f662ded27eee594fc52"
)

ONLINE_PROGRAMS = {
    "ShipIt",
    "2DayDelivery",
    "WarehouseDelivery",
    "3rdPartyDelivery",
    "GoogleGrocery",
    "Google",
}

# Costco uses different names for a few common household items.
_QUERY_SYNONYMS = {
    "toilet paper": "bath tissue",
    "toilet tissue": "bath tissue",
    "garbage bags": "trash bags",
    "laundry soap": "laundry detergent",
    "aluminum foil": "foil",
}


def _search_phrase(ingredient: str) -> str:
    normalized = " ".join((ingredient or "").casefold().split())
    for phrase, replacement in _QUERY_SYNONYMS.items():
        if phrase in normalized:
            return replacement
    return ingredient

_same_day_lock = threading.Lock()
_same_day_cache: dict[str, "SameDayClient"] = {}

_store_lock = threading.Lock()
_store_cache: dict[str, Any] | None = None

_catalog_lock = threading.Lock()
_catalog_cache: dict[str, Any] | None = None


class CostcoError(RuntimeError):
    """Raised when Costco cannot be reached or returns unusable data."""


def _user_agent() -> str:
    return config.COSTCO_USER_AGENT


def _header_base() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "User-Agent": _user_agent(),
        "Origin": "https://sameday.costco.com",
        "Referer": "https://sameday.costco.com/",
    }


def _decode_json(text: str, source: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CostcoError(f"{source} returned invalid JSON") from exc


def _read_url(request: urllib.request.Request, timeout: float, source: str) -> str:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code == 429:
            raise CostcoError(
                "Costco is rate-limiting requests (HTTP 429). Try again later."
            ) from exc
        raise CostcoError(f"HTTP {exc.code} from {source}: {body[:200]}") from exc
    except urllib.error.URLError as exc:
        raise CostcoError(f"Could not reach {source}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise CostcoError(f"{source} request timed out") from exc


class SameDayClient:
    """Small guest client for Costco's Same-Day (Instacart) storefront."""

    def __init__(self) -> None:
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.shop_id: str | None = None
        self.zone_id: str | None = None
        self.postal_code: str | None = None
        self.warehouse_number: str | None = None
        self.coordinates: dict[str, Any] | None = None

    def _reset(self) -> None:
        self.jar.clear()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.shop_id = None
        self.zone_id = None
        self.postal_code = None
        self.warehouse_number = None
        self.coordinates = None

    def _open(self, request: urllib.request.Request, timeout: float) -> str:
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise CostcoError(
                f"HTTP {exc.code} from Costco Same-Day: {body[:200]}"
            ) from exc
        except urllib.error.URLError as exc:
            raise CostcoError(
                f"Could not reach Costco Same-Day: {exc.reason}"
            ) from exc
        except TimeoutError as exc:
            raise CostcoError("Costco Same-Day request timed out") from exc

    def _graphql_get(
        self, operation: str, variables: dict[str, Any], query_hash: str
    ) -> dict[str, Any]:
        params = {
            "operationName": operation,
            "variables": json.dumps(variables, separators=(",", ":")),
            "extensions": json.dumps(
                {"persistedQuery": {"version": 1, "sha256Hash": query_hash}},
                separators=(",", ":"),
            ),
        }
        url = f"{SAME_DAY_GRAPHQL_URL}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers=_header_base())
        text = self._open(request, 30.0)
        payload = _decode_json(text, "Costco Same-Day")
        if not isinstance(payload, dict):
            raise CostcoError("Costco Same-Day returned an unexpected response")
        return payload

    def _graphql_post(
        self, operation: str, variables: dict[str, Any], query_hash: str
    ) -> dict[str, Any]:
        body = {
            "operationName": operation,
            "variables": variables,
            "extensions": {
                "persistedQuery": {"version": 1, "sha256Hash": query_hash}
            },
        }
        request = urllib.request.Request(
            SAME_DAY_GRAPHQL_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={**_header_base(), "Content-Type": "application/json"},
        )
        text = self._open(request, 30.0)
        payload = _decode_json(text, "Costco Same-Day")
        if not isinstance(payload, dict):
            raise CostcoError("Costco Same-Day returned an unexpected response")
        return payload

    def ensure_session(self, postal_code: str, force: bool = False) -> None:
        """Create a guest session and resolve the local warehouse shop."""
        with _same_day_lock:
            if (
                not force
                and self.shop_id
                and self.postal_code == str(postal_code)
            ):
                return

            self._reset()
            self.postal_code = str(postal_code)

            self._graphql_post(
                "HomepagePbiCreateGuestUserWithPostalCodeMutation",
                {"postalCode": self.postal_code},
                SAME_DAY_GUEST_HASH,
            )

            geo_payload = self._graphql_get(
                "Geolocation", {}, SAME_DAY_GEOLOCATION_HASH
            )
            geo = (
                geo_payload.get("data", {})
                .get("geolocationWithUserLocation", {})
                .get("geolocation")
                or {}
            )
            if not geo:
                raise CostcoError(
                    "Costco Same-Day did not return a location for that ZIP code."
                )

            self.zone_id = str(geo.get("zoneId") or "")
            coordinates = geo.get("coordinates") or {}
            self.coordinates = {
                "latitude": coordinates.get("latitude"),
                "longitude": coordinates.get("longitude"),
            }
            if not self.zone_id or self.coordinates.get("latitude") is None:
                raise CostcoError(
                    "Costco Same-Day did not return a delivery zone for that ZIP code."
                )
            resolved_postal = str(geo.get("postalCode") or "")
            if resolved_postal and resolved_postal != self.postal_code:
                raise CostcoError(
                    "Costco Same-Day resolved ZIP "
                    f"{resolved_postal} instead of {self.postal_code}. "
                    "Check COSTCO_ZIP or try again."
                )
            self.postal_code = resolved_postal or self.postal_code

            shop_payload = self._graphql_get(
                "DefaultShop",
                {
                    "postalCode": self.postal_code,
                    "coordinates": self.coordinates,
                    "addressId": None,
                },
                SAME_DAY_DEFAULT_SHOP_HASH,
            )
            shop = shop_payload.get("data", {}).get("defaultShop") or {}
            if not shop:
                collection = self._graphql_get(
                    "ShopCollectionScoped",
                    {
                        "retailerSlug": "costco",
                        "postalCode": self.postal_code,
                        "coordinates": self.coordinates,
                        "addressId": None,
                        "allowCanonicalFallback": False,
                    },
                    SAME_DAY_SHOP_COLLECTION_HASH,
                )
                shops = (
                    collection.get("data", {})
                    .get("shopCollection", {})
                    .get("shops", [])
                )
                shop = shops[0] if shops else {}

            if not shop:
                errors = shop_payload.get("errors") or []
                detail = ""
                if errors:
                    detail = f" ({errors[0].get('message')})"
                raise CostcoError(
                    "Costco Same-Day could not find a warehouse for that ZIP "
                    f"code{detail}."
                )

            self.shop_id = str(shop.get("id") or "")
            self.warehouse_number = str(shop.get("retailerLocationId") or "")
            if not self.shop_id or not self.warehouse_number:
                raise CostcoError(
                    "Costco Same-Day returned incomplete warehouse information."
                )

    def search(self, query: str, rows: int | None = None) -> list[dict[str, Any]]:
        """Return the local warehouse's search results as raw item records."""
        if not self.shop_id or not self.zone_id or not self.postal_code:
            raise CostcoError("Costco Same-Day session is not ready.")

        variables = {
            "action": None,
            "query": query,
            "pageViewId": str(uuid.uuid4()),
            "elevatedProductId": None,
            "searchSource": "search",
            "filters": [],
            "disableReformulation": False,
            "disableLlm": False,
            "forceInspiration": False,
            "orderBy": "bestMatch",
            "clusterId": None,
            "includeDebugInfo": False,
            "clusteringStrategy": None,
            "contentManagementSearchParams": {"itemGridColumnCount": 1},
            "shopId": self.shop_id,
            "postalCode": self.postal_code,
            "zoneId": self.zone_id,
            "first": max(1, int(rows or config.COSTCO_SEARCH_ROWS)),
        }
        payload = self._graphql_get(
            "SearchResultsPlacements", variables, SAME_DAY_SEARCH_HASH
        )
        placements = (
            payload.get("data", {})
            .get("searchResultsPlacements", {})
            .get("placements", [])
        )

        item_ids: list[str] = []
        seen: set[str] = set()
        for placement in placements:
            content = placement.get("content") if isinstance(placement, dict) else None
            if not isinstance(content, dict):
                continue
            candidates: list[str] = []
            candidates.extend(
                str(value)
                for value in (content.get("itemIds") or [])
                if str(value).startswith("items_")
            )
            for item in content.get("items") or []:
                if isinstance(item, dict) and item.get("id"):
                    candidates.append(str(item["id"]))
            for item_id in candidates:
                if item_id not in seen:
                    seen.add(item_id)
                    item_ids.append(item_id)

        if not item_ids:
            return []
        return self.items(item_ids[:60])

    def items(self, item_ids: list[str]) -> list[dict[str, Any]]:
        if not item_ids:
            return []
        variables = {
            "ids": item_ids,
            "shopId": self.shop_id,
            "zoneId": self.zone_id,
            "postalCode": self.postal_code,
        }
        payload = self._graphql_get("Items", variables, SAME_DAY_ITEMS_HASH)
        items = payload.get("data", {}).get("items") or []
        return [item for item in items if isinstance(item, dict) and item.get("name")]


def _same_day_client() -> SameDayClient:
    key = "default"
    client = _same_day_cache.get(key)
    if client is None:
        client = SameDayClient()
        _same_day_cache[key] = client
    return client


def _get_text(url: str, headers: dict[str, str], timeout: float = 30.0) -> str:
    request = urllib.request.Request(url, headers=headers)
    return _read_url(request, timeout, "Costco")


def _get_json(url: str, headers: dict[str, str]) -> Any:
    text = _get_text(url, headers)
    return _decode_json(text, "Costco")


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str]) -> Any:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
    )
    text = _read_url(request, 35.0, "Costco")
    return _decode_json(text, "Costco")


def _warehouse_headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Accept-Language": "en-us",
        "User-Agent": _user_agent(),
        "Origin": "https://www.costco.com",
        "Referer": "https://www.costco.com/",
        "client-identifier": WAREHOUSE_CLIENT_ID,
    }


def _product_headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "User-Agent": _user_agent(),
        "Origin": "https://www.costco.com",
        "Referer": "https://www.costco.com/",
        "client-identifier": PRODUCT_CLIENT_ID,
        "costco.env": "ecom",
        "costco.service": "restProduct",
    }


def _locate_warehouse(
    postal_code: str, warehouse_id: str | None = None
) -> dict[str, Any] | None:
    url = (
        f"{WAREHOUSE_LOCATOR_URL}?postalCode={urllib.parse.quote(str(postal_code))}"
        "&limit=5"
    )
    payload = _get_json(url, _warehouse_headers())
    locations = payload.get("salesLocations") or []
    if not locations:
        return None
    if warehouse_id:
        for location in locations:
            if str(location.get("salesLocationId")) == str(warehouse_id):
                return location
    locations = sorted(
        locations,
        key=lambda item: float(item.get("distance") or 9_999_999),
    )
    return locations[0]


def resolve_store(force: bool = False) -> dict[str, Any]:
    """Resolve the configured ZIP/warehouse into a Costco store descriptor."""
    global _store_cache

    with _store_lock:
        if _store_cache is not None and not force:
            return dict(_store_cache)

        zip_code = config.COSTCO_ZIP
        pinned_warehouse = config.COSTCO_WAREHOUSE_ID
        warehouse_id = pinned_warehouse
        if not zip_code and not warehouse_id:
            raise CostcoError(
                "COSTCO_ZIP is not set. Add your ZIP code to .env "
                "(see .env.example) so the app can resolve your Costco warehouse."
            )

        same_day = None
        same_day_error = None
        if zip_code and config.COSTCO_SAME_DAY:
            try:
                client = _same_day_client()
                client.ensure_session(zip_code, force=force)
                same_day = {
                    "shop_id": client.shop_id,
                    "warehouse_number": client.warehouse_number,
                    "zone_id": client.zone_id,
                    "postal_code": client.postal_code,
                }
            except CostcoError as exc:
                # The online catalog can still work without Same-Day; keep the
                # error so the UI can explain why in-store data is missing.
                same_day_error = str(exc)

        meta = None
        if zip_code:
            try:
                meta = _locate_warehouse(zip_code, pinned_warehouse)
            except CostcoError:
                meta = None

        warehouse_name = None
        address = None
        city = None
        state = None
        if meta:
            names = meta.get("name") or []
            warehouse_name = (
                names[0].get("value") if names and isinstance(names[0], dict) else None
            )
            address_meta = meta.get("address") or {}
            address = address_meta.get("line1")
            city = address_meta.get("city")
            state = address_meta.get("territory")
            if not pinned_warehouse:
                warehouse_id = str(meta.get("salesLocationId") or warehouse_id)

        if not warehouse_id and same_day:
            # Same-Day's retailerLocationId is Instacart's warehouse id, not
            # always the Costco warehouse number. Use it only as a last resort.
            warehouse_id = same_day.get("warehouse_number")

        if not warehouse_id:
            raise CostcoError(
                "Could not determine the Costco warehouse number for that ZIP code."
            )

        if warehouse_name and state:
            label = f"Costco — {warehouse_name}, {state}"
        elif city and state:
            label = f"Costco — {city}, {state}"
        else:
            label = f"Costco — Warehouse {warehouse_id}"

        _store_cache = {
            "retailer": "costco",
            "store_id": str(warehouse_id),
            "name": "Costco",
            "warehouse_name": warehouse_name,
            "address": address,
            "city": city,
            "state": state,
            "postal_code": zip_code or None,
            "url": f"https://www.costco.com/w/-/{warehouse_id}",
            "label": label,
            "same_day": same_day,
            "note": same_day_error,
        }
        return dict(_store_cache)


def _normalize_name(name: str) -> str:
    tokens = re.findall(r"[a-z0-9]+", (name or "").casefold())
    stop = {
        "a",
        "an",
        "and",
        "count",
        "ct",
        "each",
        "fl",
        "for",
        "gal",
        "gallon",
        "lb",
        "lbs",
        "oz",
        "pack",
        "the",
        "with",
    }
    return " ".join(token for token in tokens if token not in stop)[:120]


def _multipack_count(name: str | None) -> int | None:
    if not name:
        return None
    dozen = re.search(r"(?<![\d.])(\d+)\s*dozen\b", name, re.IGNORECASE)
    if dozen:
        try:
            value = int(dozen.group(1)) * 12
        except (TypeError, ValueError):
            value = 0
        if value > 1:
            return value
    match = re.search(
        r"(?<![\d.])(\d+)\s*[- ]?\s*(?:count|ct|pack|roll|rolls)\b",
        name,
        re.IGNORECASE,
    )
    if not match:
        return None
    try:
        value = int(match.group(1))
    except (TypeError, ValueError):
        return None
    return value if value > 1 else None


def _size_fields(
    name: str | None, size_text: str | None, attributes: dict[str, str] | None = None
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    candidates: list[str] = []
    if size_text and size_text.strip().casefold() not in {"each", "1 each", "ea"}:
        candidates.append(size_text)
    if attributes:
        for key in (
            "Container Size",
            "Package Net Weight",
            "Net Weight",
            "Size",
            "Quantity",
            "Count",
            "Volume",
            "Weight",
        ):
            value = attributes.get(key)
            if value:
                candidates.append(str(value))
    if name:
        candidates.append(name)

    parsed = None
    for candidate in candidates:
        parsed = size_math.parse_size_text(candidate)
        if parsed:
            break

    count = _multipack_count(name)
    if parsed and count:
        if parsed.get("category") in {"weight", "volume"}:
            parsed = dict(parsed)
            base_label = parsed.get("label") or ""
            parsed["quantity"] = float(parsed.get("quantity") or 0) * count
            parsed["label"] = f"{count} x {base_label}"
        elif parsed.get("category") == "count":
            parsed = size_math.parse_size_text(f"{count} ct")
    elif not parsed and count:
        parsed = size_math.parse_size_text(f"{count} ct")

    if not parsed:
        return None, None, size_text or None

    label = parsed.get("label") or size_text or None
    return parsed, None, label


def _price_per_unit(
    price: float | None, parsed_size: dict[str, Any] | None
) -> dict[str, Any] | None:
    if price is None or not parsed_size:
        return None
    return size_math.unit_price(
        price, parsed_size.get("quantity"), parsed_size.get("unit")
    )


def _same_day_option(item: dict[str, Any]) -> dict[str, Any] | None:
    name = item.get("name")
    if not name:
        return None

    price_data = item.get("price") or {}
    price_section = price_data.get("viewSection") or {}
    price_value = (
        price_section.get("priceValueString")
        or (price_section.get("itemDetails") or {}).get("priceValueString")
    )
    price = None
    if price_value not in (None, ""):
        try:
            price = float(str(price_value).replace("$", "").replace(",", ""))
        except (TypeError, ValueError):
            price = None
    if price is None:
        for key in ("priceString", "priceAriaLabelString"):
            text = price_section.get(key) or (
                price_section.get("itemCard") or {}
            ).get(key)
            if text:
                match = re.search(r"([0-9]+(?:\.[0-9]{1,2})?)", text.replace(",", ""))
                if match:
                    price = float(match.group(1))
                    break

    parsed_size, _, size_label = _size_fields(name, item.get("size"))
    unit_price = _price_per_unit(price, parsed_size)

    tracking = (item.get("viewSection") or {}).get("trackingProperties") or {}
    category = tracking.get("product_category_name")
    image = (item.get("viewSection") or {}).get("itemImage") or {}
    availability = item.get("availability") or {}
    canonical = item.get("productCanonicalUrl") or {}

    department = infer_department(category, name)

    return {
        "pid": item.get("productId") or item.get("id"),
        "upc": None,
        "product_name": name,
        "department": department,
        "aisle": None,
        "aisle_name": category or department,
        "shelf_name": category,
        "price": price,
        "size": size_label,
        "size_quantity": (parsed_size or {}).get("quantity"),
        "size_unit": (parsed_size or {}).get("unit"),
        "price_per_unit": (unit_price or {}).get("value"),
        "price_per_unit_label": (unit_price or {}).get("label"),
        "price_per_unit_display": size_math.format_unit_price(
            (unit_price or {}).get("value"), (unit_price or {}).get("label")
        ),
        "in_stock": bool(availability.get("available")),
        "stock_level": availability.get("stockLevel"),
        "image_url": image.get("url"),
        "product_url": canonical.get("canonicalUrl"),
        "in_store": True,
        "online_only": False,
        "warehouse_only": False,
        "channel": "warehouse",
        "source": "same_day",
        "retailer": "costco",
        "rating": None,
    }


def _online_option(
    catalog_row: dict[str, Any], product: dict[str, Any]
) -> dict[str, Any] | None:
    description = product.get("description") or {}
    name = description.get("shortDescription") or catalog_row.get("name")
    if not name:
        return None

    program_raw = product.get("programTypes") or ""
    if isinstance(program_raw, list):
        programs = {str(value) for value in program_raw}
    else:
        programs = {part.strip() for part in str(program_raw).split(",") if part.strip()}

    in_store = "InWarehouse" in programs
    online = bool(programs & ONLINE_PROGRAMS)
    online_only = not in_store
    buyable = str(product.get("buyable")) == "1"

    attributes: dict[str, str] = {}
    for attribute in product.get("attributes") or []:
        if not isinstance(attribute, dict):
            continue
        key = attribute.get("key")
        value = attribute.get("value")
        if key and value is not None:
            attributes[str(key)] = str(value)

    price_data = product.get("priceData") or {}
    try:
        price = float(price_data.get("price"))
    except (TypeError, ValueError):
        price = None
    if price is not None and price <= 0:
        price = None

    try:
        list_price = float(price_data.get("listPrice"))
    except (TypeError, ValueError):
        list_price = None
    if list_price is not None and list_price <= 0:
        list_price = None

    parsed_size, _, size_label = _size_fields(name, None, attributes)
    unit_price = _price_per_unit(price, parsed_size)
    warehouse_only = in_store and (not buyable)
    if in_store and online and buyable and price is not None:
        channel = "both"
    elif in_store:
        channel = "warehouse"
    else:
        channel = "online"

    department = infer_department(None, name)
    additional = product.get("additionalFieldData") or {}

    return {
        "pid": product.get("itemNumber") or catalog_row.get("catalog_id"),
        "upc": None,
        "product_name": name,
        "department": department,
        "aisle": None,
        "aisle_name": department,
        "shelf_name": None,
        "price": price,
        "list_price": list_price,
        "size": size_label,
        "size_quantity": (parsed_size or {}).get("quantity"),
        "size_unit": (parsed_size or {}).get("unit"),
        "price_per_unit": (unit_price or {}).get("value"),
        "price_per_unit_label": (unit_price or {}).get("label"),
        "price_per_unit_display": size_math.format_unit_price(
            (unit_price or {}).get("value"), (unit_price or {}).get("label")
        ),
        "in_stock": None,
        "stock_level": None,
        "image_url": None,
        "product_url": catalog_row.get("product_url")
        or f"https://www.costco.com/p/-/{catalog_row.get('catalog_id')}",
        "in_store": in_store,
        "online_only": online_only,
        "warehouse_only": warehouse_only,
        "channel": channel,
        "source": "online",
        "retailer": "costco",
        "rating": additional.get("rating"),
        "program_types": sorted(programs),
        "attributes": attributes,
    }


def infer_department(category: str | None, name: str | None) -> str:
    """Map a Costco/Instacart category or product name to a store department."""
    text = f"{category or ''} {name or ''}".casefold()

    rules: list[tuple[str, tuple[str, ...]]] = [
        ("Produce", ("produce", "fruit", "vegetable", "apple", "banana", "avocado",
                     "tomato", "onion", "potato", "lettuce", "spinach", "carrot",
                     "berry", "orange", "lemon", "lime", "grape", "melon",
                     "mushroom", "pepper", "broccoli", "cucumber", "celery",
                     "garlic", "herb")),
        ("Bakery & Desserts", ("bakery", "bread", "bagel", "muffin", "cake",
                               "cookie", "pie", "dessert", "croissant", "tortilla",
                               "pastry", "donut")),
        ("Deli & Prepared Foods", ("deli", "prepared", "rotisserie", "sandwich",
                                   "pizza", "soup", "salad", "sushi")),
        ("Meat & Seafood", ("meat", "beef", "chicken", "pork", "turkey", "lamb",
                            "fish", "salmon", "shrimp", "seafood", "bacon",
                            "sausage", "steak", "crab", "lobster")),
        ("Dairy & Eggs", ("dairy", "milk", "cheese", "yogurt", "egg", "butter",
                          "cream", "cottage", "kefir")),
        ("Frozen Foods", ("frozen", "ice cream", "popsicle")),
        ("Pantry & Dry Goods", ("pantry", "cereal", "pasta", "rice", "flour",
                                "sugar", "oil", "sauce", "canned", "bean", "spice",
                                "seasoning", "snack", "candy", "nut", "coffee",
                                "tea", "beverage", "water", "soda", "juice",
                                "granola", "oat", "soup mix")),
        ("Paper & Cleaning", ("paper", "towel", "tissue", "detergent", "cleaning",
                              "soap", "trash", "laundry", "dish")),
        ("Health & Personal Care", ("health", "beauty", "personal", "pharmacy",
                                    "vitamin", "shampoo", "lotion", "toothpaste",
                                    "razor", "supplement")),
        ("Pets", ("pet", "dog", "cat", "animal")),
        ("Home & Kitchen", ("kitchen", "home", "housewares", "furniture",
                            "bedding", "bath", "appliance", "cookware")),
    ]
    for department, words in rules:
        if any(word in text for word in words):
            return department
    return "Costco"


def _catalog_rows(force: bool = False) -> list[dict[str, Any]]:
    global _catalog_cache

    with _catalog_lock:
        stats = db.costco_catalog_stats()
        now = utcnow()
        age_days = None
        if stats.get("indexed_at"):
            age_days = (now - stats["indexed_at"]).days

        needs_refresh = force or not stats.get("count")
        if not needs_refresh and age_days is not None:
            needs_refresh = age_days >= config.COSTCO_INDEX_TTL_DAYS

        if needs_refresh:
            try:
                rows = _refresh_online_catalog()
                stats = db.costco_catalog_stats()
                _catalog_cache = {
                    "indexed_at": stats.get("indexed_at"),
                    "count": stats.get("count"),
                    "rows": rows,
                }
            except CostcoError:
                if not stats.get("count"):
                    raise

        if (
            _catalog_cache is None
            or _catalog_cache.get("indexed_at") != stats.get("indexed_at")
            or _catalog_cache.get("count") != stats.get("count")
        ):
            _catalog_cache = {
                "indexed_at": stats.get("indexed_at"),
                "count": stats.get("count"),
                "rows": db.costco_catalog(),
            }
        return list(_catalog_cache["rows"])


_PRODUCT_SHARD_RE = re.compile(
    r"sitemap_lw_(?:p|i)(?:_mod)?_\d+\.xml$", re.IGNORECASE
)


def _parse_product_sitemap(xml: str) -> list[dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for match in re.finditer(r"<loc>(.*?)</loc>", xml, re.DOTALL | re.IGNORECASE):
        url = html.unescape(match.group(1).strip())
        product_match = re.search(r"\.product\.(\d+)\.html$", url, re.IGNORECASE)
        canonical_match = re.search(r"/p/-/(?:.*?/)?(\d+)$", url, re.IGNORECASE)
        if product_match:
            catalog_id = product_match.group(1)
            slug = url.rsplit("/", 1)[-1][: -(len(f".product.{catalog_id}.html"))]
        elif canonical_match:
            catalog_id = canonical_match.group(1)
            slug = url.rsplit("/p/-/", 1)[-1].rsplit("/", 1)[0]
        else:
            continue

        name = urllib.parse.unquote_plus(slug)
        name = html.unescape(name).replace("-", " ")
        name = re.sub(r"\s+", " ", name).strip()
        if not name:
            continue

        rows[catalog_id] = {
            "catalog_id": catalog_id,
            "slug": slug,
            "name": name,
            "product_url": f"https://www.costco.com/p/-/{catalog_id}",
            "lastmod": None,
        }
    return list(rows.values())


def _refresh_online_catalog() -> list[dict[str, Any]]:
    index_headers = {
        "Accept": "application/xml,text/xml,*/*",
        "User-Agent": _user_agent(),
    }
    index = _get_text(SITEMAP_INDEX_URL, index_headers, timeout=40.0)
    shard_urls = [
        html.unescape(value.strip())
        for value in re.findall(r"<loc>(.*?)</loc>", index, re.DOTALL | re.IGNORECASE)
    ]
    shards = [url for url in shard_urls if _PRODUCT_SHARD_RE.search(url)]
    if not shards:
        raise CostcoError("Costco product sitemap did not list any product shards.")

    rows: dict[str, dict[str, Any]] = {}
    for index, url in enumerate(shards):
        if index and config.COSTCO_REQUEST_DELAY_SECONDS:
            time.sleep(config.COSTCO_REQUEST_DELAY_SECONDS)
        xml = _get_text(url, index_headers, timeout=60.0)
        for row in _parse_product_sitemap(xml):
            rows[row["catalog_id"]] = row

    if not rows:
        raise CostcoError("Costco product sitemap was empty.")

    ordered = sorted(rows.values(), key=lambda row: row["catalog_id"])
    db.replace_costco_catalog(ordered)
    return ordered


def _online_candidates(
    ingredient: str, rows: list[dict[str, Any]], limit: int
) -> list[dict[str, Any]]:
    terms = matching.search_terms(ingredient)
    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        result = matching.score_name(row.get("name") or "", terms)
        if result is None:
            continue
        scored.append((float(result["score"]), row))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in scored[:limit]]


def _fetch_online_products(
    catalog_ids: list[str], warehouse_number: str
) -> list[dict[str, Any]]:
    catalog_ids = [
        str(value) for value in catalog_ids if str(value).isdigit()
    ]
    if not catalog_ids:
        return []

    item_list = ", ".join(f'"{value}"' for value in catalog_ids)
    query = f"""query {{
      products(
        itemNumbers: [{item_list}],
        clientId: "{PRODUCT_CLIENT_ID}",
        locale: "en-us",
        warehouseNumber: "{warehouse_number}"
      ) {{
        catalogData {{
          itemNumber
          itemId
          buyable
          programTypes
          priceData {{ price listPrice }}
          description {{ shortDescription longDescription marketingStatement }}
          additionalFieldData {{ rating numberOfRating membershipReqd maxItemOrderQty }}
          attributes {{ key value type }}
          fieldData {{ mfPartNumber mfName }}
        }}
      }}
    }}"""
    payload = _post_json(
        PRODUCT_GRAPHQL_URL, {"query": query}, _product_headers()
    )
    if not isinstance(payload, dict):
        raise CostcoError("Costco product search returned an unexpected response")
    data = payload.get("data") or {}
    products = data.get("products") or {}
    return [
        product
        for product in products.get("catalogData") or []
        if isinstance(product, dict)
    ]


def _merge_options(
    same_day: list[dict[str, Any]], online: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    by_name: dict[str, dict[str, Any]] = {}
    merged: list[dict[str, Any]] = []

    for option in same_day:
        key = _normalize_name(option.get("product_name"))
        if key and key not in by_name:
            by_name[key] = option
            merged.append(option)

    for option in online:
        key = _normalize_name(option.get("product_name"))
        existing = by_name.get(key) if key else None
        if existing is None:
            merged.append(option)
            continue

        existing["online_price"] = option.get("price")
        existing["online_product_url"] = option.get("product_url")
        existing["online_channel"] = option.get("channel")
        existing["warehouse_only"] = bool(option.get("warehouse_only"))
        existing["online_only"] = False
        existing["in_store"] = True
        if option.get("channel") in {"both", "online"}:
            existing["channel"] = "both"
        if existing.get("price") is None and option.get("price") is not None:
            existing["price"] = option.get("price")
            existing["price_per_unit"] = option.get("price_per_unit")
            existing["price_per_unit_label"] = option.get("price_per_unit_label")
            existing["price_per_unit_display"] = option.get(
                "price_per_unit_display"
            )
        if not existing.get("image_url") and option.get("image_url"):
            existing["image_url"] = option.get("image_url")

    return merged


def _choose_best(
    options: list[dict[str, Any]], ingredient: str
) -> dict[str, Any] | None:
    terms = matching.search_terms(ingredient)
    best = None
    best_score = float("-inf")

    for option in options:
        result = matching.score_name(option.get("product_name") or "", terms)
        if result is None:
            continue
        score = float(result["score"])
        if option.get("in_store"):
            score += 18.0
        if option.get("source") == "same_day":
            score += 14.0
        if option.get("channel") == "both":
            score += 10.0
        if option.get("channel") == "warehouse":
            score += 4.0
        if option.get("online_only"):
            score -= 14.0
        if option.get("in_stock") is True:
            score += 8.0
        if option.get("price") is not None:
            score += 3.0
        else:
            score -= 8.0
        if score > best_score:
            best_score = score
            best = option
    return best


def build_alternatives(options: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def sort_key(option: dict[str, Any]) -> tuple:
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


def _row_common(
    ingredient: str,
    query: str,
    store: dict[str, Any],
    cached_at: datetime,
) -> dict[str, Any]:
    return {
        "ingredient": ingredient,
        "query": query,
        "status": "found",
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
        "retailer": "costco",
        "in_store": None,
        "online_only": None,
        "warehouse_only": None,
        "channel": None,
        "product_url": None,
        "category": None,
    }


def to_row(
    option: dict[str, Any],
    ingredient: str,
    query: str,
    store: dict[str, Any],
    cached_at: datetime,
    alternatives: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    row = _row_common(ingredient, query, store, cached_at)
    row.update(
        {
            "product_name": option.get("product_name"),
            "pid": option.get("pid"),
            "upc": option.get("upc"),
            "department": option.get("department"),
            "aisle": option.get("aisle"),
            "aisle_name": option.get("aisle_name"),
            "shelf_name": option.get("shelf_name"),
            "price": option.get("price"),
            "size": option.get("size"),
            "size_quantity": option.get("size_quantity"),
            "size_unit": option.get("size_unit"),
            "price_per_unit": option.get("price_per_unit"),
            "price_per_unit_label": option.get("price_per_unit_label"),
            "alternatives": json.dumps(
                alternatives or [], ensure_ascii=False, separators=(",", ":")
            ),
            "in_stock": option.get("in_stock"),
            "image_url": option.get("image_url"),
            "in_store": option.get("in_store"),
            "online_only": option.get("online_only"),
            "warehouse_only": option.get("warehouse_only"),
            "channel": option.get("channel"),
            "product_url": option.get("product_url"),
            "category": option.get("shelf_name"),
        }
    )
    return row


def not_found_row(
    ingredient: str,
    query: str,
    store: dict[str, Any],
    cached_at: datetime,
) -> dict[str, Any]:
    row = _row_common(ingredient, query, store, cached_at)
    row["status"] = "not_found"
    return row


def lookup(ingredient: str, store: dict[str, Any]) -> dict[str, Any]:
    """Look up one ingredient across the local warehouse and the online store."""
    search_ingredient = _search_phrase(ingredient)
    query = matching.build_query(search_ingredient)
    now = utcnow()

    same_day_options: list[dict[str, Any]] = []
    same_day_error = None
    if store.get("same_day") and config.COSTCO_SAME_DAY:
        try:
            client = _same_day_client()
            postal = store.get("postal_code") or config.COSTCO_ZIP
            client.ensure_session(postal)
            try:
                items = client.search(query)
            except CostcoError:
                # The guest session can expire; refresh it once and retry.
                client.ensure_session(postal, force=True)
                items = client.search(query)
            for item in items:
                option = _same_day_option(item)
                if option is not None:
                    same_day_options.append(option)
        except CostcoError as exc:
            same_day_error = str(exc)

    online_options: list[dict[str, Any]] = []
    online_error = None
    if config.COSTCO_ONLINE:
        try:
            rows = _catalog_rows()
            candidates = _online_candidates(
                search_ingredient,
                rows,
                max(1, config.COSTCO_ONLINE_CANDIDATES),
            )
            if candidates:
                by_id = {row["catalog_id"]: row for row in candidates}
                products = _fetch_online_products(
                    list(by_id), str(store["store_id"])
                )
                for product in products:
                    catalog_id = str(product.get("itemNumber") or "")
                    catalog_row = by_id.get(catalog_id)
                    if catalog_row is None:
                        continue
                    option = _online_option(catalog_row, product)
                    if option is not None:
                        online_options.append(option)
        except CostcoError as exc:
            online_error = str(exc)

    options = _merge_options(same_day_options, online_options)
    terms = matching.search_terms(search_ingredient)
    options = [
        option
        for option in options
        if matching.score_name(option.get("product_name") or "", terms) is not None
    ]
    if not options:
        row = not_found_row(ingredient, query, store, now)
        if same_day_error or online_error:
            row["note"] = " · ".join(
                value for value in (same_day_error, online_error) if value
            )
        return row

    best = _choose_best(options, search_ingredient)
    if best is None:
        row = not_found_row(ingredient, query, store, now)
        if same_day_error or online_error:
            row["note"] = " · ".join(
                value for value in (same_day_error, online_error) if value
            )
        return row

    alternatives = build_alternatives(options)
    return to_row(best, ingredient, query, store, now, alternatives=alternatives)
