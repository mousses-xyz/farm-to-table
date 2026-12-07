"""Application configuration, loaded from the environment and .env file."""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the app has no python-dotenv dependency."""
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]

        # Real environment variables win over .env entries.
        os.environ.setdefault(key, value)


_load_dotenv(PROJECT_ROOT / ".env")


def _env_str(name: str, default: str) -> str:
    return os.environ.get(name, default).strip()


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


DATA_DIR = Path(os.environ.get("FARM_TO_TABLE_DATA_DIR", PROJECT_ROOT / "data"))
DB_PATH = Path(os.environ.get("FARM_TO_TABLE_DB_PATH", DATA_DIR / "cache.duckdb"))
WEB_DIR = PROJECT_ROOT / "web"

SAFEWAY_STORE_URL = _env_str(
    "SAFEWAY_STORE_URL",
    "https://local.safeway.com/safeway/xx/your-city/your-store.html",
)
SAFEWAY_STORE_ID = os.environ.get("SAFEWAY_STORE_ID", "").strip() or None
SAFEWAY_BANNER = _env_str("SAFEWAY_BANNER", "safeway")
SAFEWAY_CHANNEL = _env_str("SAFEWAY_CHANNEL", "pickup")

# Public browser-facing key used by safeway.com's own storefront.
SAFEWAY_SUBSCRIPTION_KEY = _env_str(
    "SAFEWAY_SUBSCRIPTION_KEY", "e914eec9448c4d5eb672debf5011cf8f"
)
SAFEWAY_USER_AGENT = _env_str(
    "SAFEWAY_USER_AGENT",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
)

CACHE_TTL_DAYS = max(1, _env_int("CACHE_TTL_DAYS", 30))
SEARCH_ROWS = max(1, _env_int("SAFEWAY_SEARCH_ROWS", 8))
REQUEST_DELAY_SECONDS = max(0.0, _env_float("SAFEWAY_REQUEST_DELAY_SECONDS", 0.2))

# Perimeter departments are visited before the numbered centre aisles by
# default. Override with a comma-separated LOCATION_ORDER env var.
LOCATION_ORDER = [
    part.strip()
    for part in _env_str(
        "LOCATION_ORDER",
        "Produce,Bakery,Deli,Meat & Seafood,Seafood,Floral,Pharmacy",
    ).split(",")
    if part.strip()
]
NAMED_LOCATION_RANK = {name.casefold(): index for index, name in enumerate(LOCATION_ORDER)}

HOST = _env_str("HOST", "127.0.0.1")
PORT = _env_int("PORT", 5000)
