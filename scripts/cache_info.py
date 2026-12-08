#!/usr/bin/env python3
"""Show the local DuckDB cache status."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app import service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--retailer",
        default="safeway",
        help="Retailer to inspect: safeway (default) or costco.",
    )
    parser.add_argument("--json", action="store_true", help="Print raw JSON.")
    args = parser.parse_args()

    try:
        data = service.cache_stats(args.retailer)
    except (
        ValueError,
        service.safeway.SafewayError,
        service.costco.CostcoError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(data, indent=2, default=str))
        return 0

    store = data.get("store") or {}
    print(store.get("label") or "Safeway")
    print(f"Database:      {data['db_path']}")
    print(f"Snapshot rows: {data['total']}")
    print(f"Older than {data['ttl_days']}d: {data['stale']}")
    print(f"Oldest entry:  {data['oldest_cached_at'] or '—'}")
    print(f"Newest entry:  {data['newest_cached_at'] or '—'}")
    if "catalog_products" in data:
        print(f"Online index:  {data['catalog_products']} products")
        print(f"Indexed at:    {data['catalog_indexed_at'] or '—'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
