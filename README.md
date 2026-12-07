# Farm to Table

Paste a semi-formatted ingredient list, and this local app looks each item up
at your Safeway store, then sorts the list by physical aisle (with ingredient
name as the secondary sort). Results are cached in DuckDB so repeat lookups
are instant, and a **Refresh cache** button re-checks anything older than 30
days. The checklist works like Text2Shop: check items off as you shop, add
more, adjust quantities, remove individual items, or clear checked/all. A
separate **Recipes** tab stores reusable ingredient lists in DuckDB and can
add them to the shopping list.

## What it does

- Parses text the same way [Text2Shop](../Text2Shop) does: commas, new lines,
  numbered lists, bullets, checkboxes, and case-insensitive de-duplication.
  Matching Text2Shop, a line that starts with a number/quantity is not
  comma-split, so `2 cups flour, eggs` is treated as one item; put those on
  separate lines instead.
- Searches Safeway's store-scoped product search for each ingredient.
- Picks the most plausible product and records its physical aisle
  (`Aisle 16`, `Produce`, `Bakery`, etc.), department, shelf, price, size, and
  availability.
- Normalises package sizes (oz/lb/gal/fl oz/ct) and calculates a unit price:
  `$/oz` for weight, `$/fl oz` for liquids, and `$/ct` or `$/ea` for counts.
- Keeps the store's complete search result set for each ingredient. When more
  than one product comes back, the item shows a **Compare** button with a
  side-by-side table of brands/products sorted by price per unit (lowest
  first). Everything in that table comes directly from the Safeway search.
- Product images open a full-size preview; clicking anywhere on the preview
  closes it.
- Caches every result in `data/cache.duckdb` with a `cached_at` timestamp plus
  the structured size, unit-price, and comparison fields.
- Sorts by store location first, then ingredient name.
- Supports checking items off, adding more, removing individual items, clearing
  checked items, and clearing the whole list. Checklist state is saved in
  `localStorage`.
- Each item has a quantity stepper. `+`/`−` change the count without another
  Safeway request; when the count is 1 the `−` becomes a trash can that removes
  the item. The summary shows an estimated total and each row shows its line
  total when quantity is above 1.
- Saves reusable recipes (name + semi-formatted ingredients) in a DuckDB
  `recipes` table. The **Recipes** tab can create, edit, delete, and add a
  recipe's ingredients to the shopping list. The shopping list can also be
  saved as a recipe.
- On refresh, re-queries only cached rows older than 30 days and updates both
  the result and the cache date.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python run.py
```

Then open <http://127.0.0.1:5000>.

If `.venv/` already exists in this workspace, skip the first two commands and
just use `.venv/bin/python run.py`. On a fresh clone, copy `.env.example` to
`.env` first; this workspace already has a gitignored `.env` with:

```dotenv
SAFEWAY_STORE_URL=https://local.safeway.com/safeway/xx/your-city/your-store.html
```

The store id (`1234`) and address are resolved from that page automatically.
See `.env.example` for optional overrides.

## Recipes

The **Recipes** tab stores each recipe as a name plus the same semi-formatted
ingredient text the shopping list accepts. Recipes live in the `recipes` table
in the same DuckDB file as the cache (`recipe_id`, `name`, `ingredients`,
`created_at`, `updated_at`).

- **New recipe** opens the editor.
- **Add to list** switches to the shopping tab and appends the recipe's
  ingredients to the current list (or starts a new list if it is empty).
- **Save as recipe** on the shopping list opens the recipe editor prefilled
  with the current ingredient names.
- Recipes are cached only in DuckDB; the shopping list's checked state and
  quantities are still stored in browser `localStorage`.

## Comparing products

Each live lookup saves the full `docs` list Safeway returned for that query in
the cache row's `alternatives` JSON column. The UI adds a **Compare N** button
when the search returned more than one product.

The comparison dialog shows every result Safeway returned, with product name,
size, price, unit price, aisle/department, and stock. Rows are sorted by unit
price ascending; products without a computable unit price go last. The matcher's
current pick is highlighted as **Selected**. The number of candidates follows
`SAFEWAY_SEARCH_ROWS` (default `8`); raise it for more brands per comparison.

Cached rows created before the comparison feature was added have no
alternatives and will not show a **Compare** button until their cache entry is
refreshed. The app does not make extra requests for fresh cache rows, so wait
for the entry to age past the TTL, run **Refresh cache** then, or force an
immediate update with `scripts/search.py --force "ingredient"`.

## Command-line scripts

Use these if you want the sorting/cache behaviour without the UI:

```bash
# Sort a list; values can be passed as one quoted string
.venv/bin/python scripts/search.py "milk, eggs, bread, lasagna noodles"

# Or read from a file / stdin
.venv/bin/python scripts/search.py --file list.txt
cat list.txt | .venv/bin/python scripts/search.py --file -

# Refresh cached rows older than CACHE_TTL_DAYS (default 30)
.venv/bin/python scripts/refresh_cache.py

# Inspect the cache
.venv/bin/python scripts/cache_info.py
```

`search.py --json` and `refresh_cache.py --json` print raw JSON for scripting.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The tests cover the Text2Shop parser port, aisle sorting, product matching,
package-size normalisation, unit-price math (including `pricePer` fallbacks),
comparison sorting and caching, DuckDB upserts/staleness, recipe CRUD and
validation, the recipe JSON API, and the lookup/refresh service flow without
hitting the network.

## How the cache works

Each row is keyed by `store_id + normalised ingredient`, so `Milk`, `milk`, and
`  MILK ` share one cache entry. The row also stores a canonical size quantity
and unit (`size_quantity` / `size_unit`), the derived `price_per_unit` /
`price_per_unit_label`, and an `alternatives` JSON list of the products
Safeway returned, so cached results keep their per-ounce math and comparison
options without a second Safeway request.

The same DuckDB file also holds the `recipes` table. It is created
automatically alongside `ingredient_cache`, so existing databases pick it up
without a migration step.

On a normal lookup:

1. Fresh and stale cache entries are both used if they exist, so the UI opens
   quickly and shows a **Stale** badge for anything older than the TTL.
2. Ingredients with no cache entry are searched live and inserted.
3. If a live search fails, the item is shown as an error (and is not cached).

The refresh button / `refresh_cache.py`:

1. Selects rows where `cached_at` is older than 30 days.
2. Re-runs the live Safeway search for each one, sequentially, with a small
   delay.
3. Updates the cached result and `cached_at` on success.
4. Leaves the old row untouched on failure so it can be retried next time.

## Sort order

Locations sort as:

1. Named perimeter departments in `LOCATION_ORDER` (default: Produce, Bakery,
   Deli, Meat & Seafood, Seafood, Floral, Pharmacy).
2. Numbered aisles numerically (`Aisle 2` before `Aisle 16`).
3. Anything else alphabetically, last.

Within the same location, ingredients sort alphabetically by name. Adjust the
perimeter order with:

```dotenv
LOCATION_ORDER=Bakery,Produce,Deli,Meat & Seafood
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SAFEWAY_STORE_URL` | your store | Local Safeway page used to resolve store id/address |
| `SAFEWAY_STORE_ID` | resolved from page | Optional fallback store id |
| `CACHE_TTL_DAYS` | `30` | Age at which cached rows are considered stale |
| `LOCATION_ORDER` | `Produce,Bakery,Deli,Meat & Seafood,Seafood,Floral,Pharmacy` | Named department sort order |
| `FARM_TO_TABLE_DB_PATH` | `data/cache.duckdb` | DuckDB file location |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Local server binding |
| `SAFEWAY_REQUEST_DELAY_SECONDS` | `0.2` | Delay between live searches |
| `SAFEWAY_SEARCH_ROWS` | `8` | Candidate products fetched per ingredient |
| `SAFEWAY_CHANNEL` | `pickup` | Passed through to the Safeway search |
| `SAFEWAY_SUBSCRIPTION_KEY` | public browser key | Override if Safeway rotates it |

## Notes and limitations

- Only one Safeway store (the one in `.env`) is supported.
- The Safeway search endpoint is undocumented and browser-facing. The bundled
  subscription key is a public value from Safeway's own web assets (not a user
  secret), but it can rotate or the endpoint can change. The app surfaces
  network failures rather than crashing.
- The matcher trusts Safeway's search rank, prefers in-stock items, and
  requires the product name to share a meaningful token with the ingredient.
  It picks one product per ingredient automatically; the matched product name
  is always shown in the UI so you can spot a bad match.
- Aisles and availability are store data and can change. Refresh stale entries
  if something looks off.
- This is a local personal tool, not affiliated with Safeway/Albertsons.

### Rate limiting

The endpoint is fronted by Imperva/Akamai and does not advertise rate limits
via `x-ratelimit-*` or `Retry-After` headers. A one-off probe on 2026-12-07
made 52 requests against store 1234:

- 20 sequential requests with 100 ms gaps — all HTTP 200
- 12 concurrent requests — all HTTP 200
- 20 sequential requests with no delay — all HTTP 200
- Median latency was about 0.55 s; no 429/403 responses were seen

The app still paces live searches with `SAFEWAY_REQUEST_DELAY_SECONDS=0.2`.
Increase that value for large refreshes, or if Safeway starts throttling.

## Layout

```text
app/          Flask API, DuckDB cache + recipes, Safeway search, parser, business logic
web/          Vanilla HTML/CSS/JS UI served by Flask
scripts/      search, refresh, and cache-info CLI commands
tests/        unittest suite
data/         DuckDB file (gitignored, created on first use)
run.py        Local web server entry point
```
