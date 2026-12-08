#!/usr/bin/env python3
"""Search a retailer for a pasted ingredient list and print it in aisle order."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app import service  # noqa: E402


def _read_text(args: argparse.Namespace) -> str:
    if args.file:
        if args.file == "-":
            return sys.stdin.read()
        return Path(args.file).read_text(encoding="utf-8")
    return " ".join(args.text)


def _print_human(data: dict) -> None:
    store = data.get("store") or {}
    if store.get("label"):
        print(store["label"])
        print()

    last_location = None
    for item in data["items"]:
        location = item.get("aisle") or item.get("department") or "Unknown"
        if location != last_location:
            print(f"{location}")
            print("-" * max(12, len(location)))
            last_location = location

        ingredient = item.get("ingredient") or ""
        if item["status"] == "found":
            price = (
                f" ${item['price']:.2f}"
                if isinstance(item.get("price"), (int, float))
                else ""
            )
            size = f" [{item['size']}]" if item.get("size") else ""
            unit_price = (
                f" ({item['price_per_unit_display']})"
                if item.get("price_per_unit_display")
                else ""
            )
            stock = "" if item.get("in_stock") is not False else " (out of stock)"
            channel = ""
            if item.get("online_only"):
                channel = " (online only)"
            elif item.get("in_store"):
                channel = " (in warehouse)"
            print(
                f"  {ingredient:<26} {item.get('product_name')}"
                f"{size}{price}{unit_price}{stock}{channel}"
            )
        elif item["status"] == "not_found":
            print(f"  {ingredient:<26} (no matching product)")
        else:
            print(f"  {ingredient:<26} (error: {item.get('error')})")

    summary = data["summary"]
    print()
    print(
        f"{summary['total']} ingredients · {summary['found']} found · "
        f"{summary['not_found']} not found · {summary['errors']} errors · "
        f"{summary['live_fetches']} live"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "text",
        nargs="*",
        help="Ingredient text, e.g. 'milk, eggs, bread' or a quoted multi-line list.",
    )
    parser.add_argument("--file", help="Read ingredients from a file ('-' for stdin).")
    parser.add_argument(
        "--retailer",
        default="safeway",
        help="Retailer to use: safeway (default) or costco.",
    )
    parser.add_argument("--json", action="store_true", help="Print raw JSON.")
    args = parser.parse_args()

    text = _read_text(args)
    if not text.strip():
        parser.error("provide ingredient text or --file")

    try:
        data = service.lookup_text(text, args.retailer)
    except (
        ValueError,
        service.safeway.SafewayError,
        service.costco.CostcoError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(data, indent=2, default=str))
    else:
        _print_human(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
