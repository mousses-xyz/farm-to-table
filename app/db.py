"""DuckDB-backed last-fetch snapshots plus recipe storage.

Ingredient rows are written after every live Safeway lookup so the most recent
fetch date and product details are available for inspection. Lookups never read
these rows back to answer a request.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterator

import duckdb

from . import config
from .timeutil import utcnow

_LOCK = threading.RLock()

_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS ingredient_cache (
    cache_key VARCHAR PRIMARY KEY,
    ingredient VARCHAR NOT NULL,
    query VARCHAR,
    status VARCHAR NOT NULL,
    product_name VARCHAR,
    pid VARCHAR,
    upc VARCHAR,
    department VARCHAR,
    aisle VARCHAR,
    aisle_name VARCHAR,
    shelf_name VARCHAR,
    price DOUBLE,
    size VARCHAR,
    size_quantity DOUBLE,
    size_unit VARCHAR,
    price_per_unit DOUBLE,
    price_per_unit_label VARCHAR,
    alternatives VARCHAR,
    in_stock BOOLEAN,
    image_url VARCHAR,
    store_id VARCHAR NOT NULL,
    store_url VARCHAR,
    cached_at TIMESTAMP NOT NULL
)
"""

# DuckDB 1.4.x refuses to update an indexed non-key column during an upsert,
# and the cache stays small enough that a scan is effectively free. Drop the
# old index as a migration for databases created by earlier versions.
_DROP_INDEX_SQL = "DROP INDEX IF EXISTS idx_ingredient_cache_store_time"

_MIGRATIONS = [
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS size_quantity DOUBLE",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS size_unit VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS price_per_unit DOUBLE",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS price_per_unit_label VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS alternatives VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS retailer VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS in_store BOOLEAN",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS online_only BOOLEAN",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS warehouse_only BOOLEAN",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS channel VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS product_url VARCHAR",
    "ALTER TABLE ingredient_cache ADD COLUMN IF NOT EXISTS category VARCHAR",
]

_COSTCO_CATALOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS costco_catalog (
    catalog_id VARCHAR PRIMARY KEY,
    slug VARCHAR,
    name VARCHAR NOT NULL,
    product_url VARCHAR NOT NULL,
    lastmod VARCHAR,
    indexed_at TIMESTAMP NOT NULL
)
"""

_RECIPES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS recipes (
    recipe_id VARCHAR PRIMARY KEY,
    name VARCHAR NOT NULL,
    ingredients VARCHAR NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
)
"""

RECIPE_COLUMNS = [
    "recipe_id",
    "name",
    "ingredients",
    "created_at",
    "updated_at",
]

COLUMNS = [
    "cache_key",
    "ingredient",
    "query",
    "status",
    "product_name",
    "pid",
    "upc",
    "department",
    "aisle",
    "aisle_name",
    "shelf_name",
    "price",
    "size",
    "size_quantity",
    "size_unit",
    "price_per_unit",
    "price_per_unit_label",
    "alternatives",
    "in_stock",
    "image_url",
    "store_id",
    "store_url",
    "cached_at",
    "retailer",
    "in_store",
    "online_only",
    "warehouse_only",
    "channel",
    "product_url",
    "category",
]


@contextmanager
def _connection() -> Iterator[duckdb.DuckDBPyConnection]:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(config.DB_PATH))
    try:
        con.execute(_TABLE_SQL)
        con.execute(_DROP_INDEX_SQL)
        for statement in _MIGRATIONS:
            con.execute(statement)
        con.execute(_RECIPES_TABLE_SQL)
        con.execute(_COSTCO_CATALOG_TABLE_SQL)
        yield con
    finally:
        con.close()


def _fetch_dicts(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    if cursor.description is None:
        return []
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def get_many(cache_keys: list[str]) -> dict[str, dict[str, Any]]:
    if not cache_keys:
        return {}

    placeholders = ", ".join("?" for _ in cache_keys)
    with _LOCK, _connection() as con:
        cursor = con.execute(
            f"SELECT * FROM ingredient_cache WHERE cache_key IN ({placeholders})",
            cache_keys,
        )
        rows = _fetch_dicts(cursor)
    return {row["cache_key"]: row for row in rows}


def upsert(row: dict[str, Any]) -> None:
    values = []
    for column in COLUMNS:
        value = row.get(column)
        if column == "cached_at" and value is None:
            value = utcnow()
        values.append(value)

    if values[COLUMNS.index("ingredient")] is None:
        raise ValueError("ingredient is required")

    placeholders = ", ".join("?" for _ in COLUMNS)
    updates = ", ".join(
        f"{column} = excluded.{column}" for column in COLUMNS if column != "cache_key"
    )
    sql = (
        f"INSERT INTO ingredient_cache ({', '.join(COLUMNS)}) "
        f"VALUES ({placeholders}) "
        f"ON CONFLICT (cache_key) DO UPDATE SET {updates}"
    )

    with _LOCK, _connection() as con:
        con.execute(sql, values)


def stale_rows(
    store_id: str, ttl_days: int, retailer: str | None = None
) -> list[dict[str, Any]]:
    cutoff = utcnow() - timedelta(days=ttl_days)
    sql = """
        SELECT * FROM ingredient_cache
        WHERE store_id = ? AND cached_at < ?
    """
    params: list[Any] = [store_id, cutoff]
    if retailer:
        sql += " AND (retailer = ? OR (? = 'safeway' AND retailer IS NULL))"
        params.extend([retailer, retailer])
    sql += " ORDER BY cached_at ASC, ingredient ASC"
    with _LOCK, _connection() as con:
        cursor = con.execute(sql, params)
        return _fetch_dicts(cursor)


def stats(
    store_id: str, ttl_days: int, retailer: str | None = None
) -> dict[str, Any]:
    cutoff = utcnow() - timedelta(days=ttl_days)
    sql = """
        SELECT
            count(*),
            coalesce(sum(CASE WHEN cached_at < ? THEN 1 ELSE 0 END), 0),
            min(cached_at),
            max(cached_at)
        FROM ingredient_cache
        WHERE store_id = ?
    """
    params: list[Any] = [cutoff, store_id]
    if retailer:
        sql += " AND (retailer = ? OR (? = 'safeway' AND retailer IS NULL))"
        params.extend([retailer, retailer])
    with _LOCK, _connection() as con:
        total, stale, oldest, newest = con.execute(sql, params).fetchone()

    return {
        "total": int(total or 0),
        "stale": int(stale or 0),
        "oldest_cached_at": oldest,
        "newest_cached_at": newest,
    }


def all_rows(store_id: str | None = None) -> list[dict[str, Any]]:
    with _LOCK, _connection() as con:
        if store_id:
            cursor = con.execute(
                "SELECT * FROM ingredient_cache WHERE store_id = ? ORDER BY cached_at ASC",
                [store_id],
            )
        else:
            cursor = con.execute(
                "SELECT * FROM ingredient_cache ORDER BY cached_at ASC"
            )
        return _fetch_dicts(cursor)


def clear(store_id: str | None = None) -> None:
    with _LOCK, _connection() as con:
        if store_id:
            con.execute("DELETE FROM ingredient_cache WHERE store_id = ?", [store_id])
        else:
            con.execute("DELETE FROM ingredient_cache")


def list_recipes() -> list[dict[str, Any]]:
    with _LOCK, _connection() as con:
        cursor = con.execute(
            "SELECT * FROM recipes ORDER BY lower(name) ASC, name ASC"
        )
        return _fetch_dicts(cursor)


def get_recipe(recipe_id: str) -> dict[str, Any] | None:
    with _LOCK, _connection() as con:
        cursor = con.execute(
            "SELECT * FROM recipes WHERE recipe_id = ?",
            [recipe_id],
        )
        rows = _fetch_dicts(cursor)
    return rows[0] if rows else None


def save_recipe(row: dict[str, Any]) -> None:
    values = [row.get(column) for column in RECIPE_COLUMNS]
    if not values[RECIPE_COLUMNS.index("recipe_id")]:
        raise ValueError("recipe_id is required")
    if not values[RECIPE_COLUMNS.index("name")]:
        raise ValueError("name is required")
    if not values[RECIPE_COLUMNS.index("ingredients")]:
        raise ValueError("ingredients are required")

    placeholders = ", ".join("?" for _ in RECIPE_COLUMNS)
    updates = ", ".join(
        f"{column} = excluded.{column}"
        for column in RECIPE_COLUMNS
        if column != "recipe_id"
    )
    sql = (
        f"INSERT INTO recipes ({', '.join(RECIPE_COLUMNS)}) "
        f"VALUES ({placeholders}) "
        f"ON CONFLICT (recipe_id) DO UPDATE SET {updates}"
    )

    with _LOCK, _connection() as con:
        con.execute(sql, values)


def delete_recipe(recipe_id: str) -> bool:
    with _LOCK, _connection() as con:
        existing = con.execute(
            "SELECT 1 FROM recipes WHERE recipe_id = ?",
            [recipe_id],
        ).fetchone()
        if existing is None:
            return False
        con.execute("DELETE FROM recipes WHERE recipe_id = ?", [recipe_id])
        return True


def replace_costco_catalog(rows: list[dict[str, Any]]) -> None:
    """Replace the local Costco.com product-name index."""
    if not rows:
        return

    indexed_at = utcnow()
    values = [
        (
            str(row.get("catalog_id")),
            row.get("slug"),
            row.get("name"),
            row.get("product_url"),
            row.get("lastmod"),
            indexed_at,
        )
        for row in rows
        if row.get("catalog_id") and row.get("name") and row.get("product_url")
    ]
    if not values:
        return

    with _LOCK, _connection() as con:
        con.execute("DELETE FROM costco_catalog")
        con.executemany(
            """
            INSERT INTO costco_catalog
                (catalog_id, slug, name, product_url, lastmod, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            values,
        )


def costco_catalog() -> list[dict[str, Any]]:
    with _LOCK, _connection() as con:
        cursor = con.execute(
            "SELECT catalog_id, slug, name, product_url, lastmod, indexed_at "
            "FROM costco_catalog ORDER BY catalog_id"
        )
        return _fetch_dicts(cursor)


def costco_catalog_stats() -> dict[str, Any]:
    with _LOCK, _connection() as con:
        total, indexed_at = con.execute(
            "SELECT count(*), max(indexed_at) FROM costco_catalog"
        ).fetchone()
    return {"count": int(total or 0), "indexed_at": indexed_at}
