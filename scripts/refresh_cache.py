#!/usr/bin/env python3
"""Re-fetch snapshot rows older than the TTL.

The web UI does not read snapshots; this script is an optional maintenance
tool for refreshing stored fetch metadata.
"""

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
        "--ttl-days",
        type=int,
        default=None,
        help="Refresh rows older than this many days (default: CACHE_TTL_DAYS, 30).",
    )
    parser.add_argument(
        "--retailer",
        default="safeway",
        help="Retailer to refresh: safeway (default) or costco.",
    )
    parser.add_argument("--json", action="store_true", help="Print raw JSON.")
    args = parser.parse_args()

    if args.ttl_days is not None and not 1 <= args.ttl_days <= 3650:
        parser.error("--ttl-days must be between 1 and 3650")

    try:
        data = service.refresh_stale(args.ttl_days, args.retailer)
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
    if store.get("label"):
        print(store["label"])
        print()

    print(
        f"Checked {data['checked']} snapshot(s) older than "
        f"{data['ttl_days']} days."
    )
    print(f"Refreshed {data['refreshed']} · failed {data['failed']}")

    for item in data["items"]:
        location = item.get("aisle") or item.get("department") or "Unknown"
        print(
            f"  {item['ingredient']:<26} {location:<16} "
            f"{item.get('product_name') or '(no match)'}"
        )

    for error in data["errors"]:
        print(f"  failed: {error['ingredient']} — {error['error']}")

    stats = data.get("stats") or {}
    print()
    print(
        f"Snapshots now: {stats.get('total', 0)} total, "
        f"{stats.get('stale', 0)} still stale."
    )
    return 0 if data["failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
