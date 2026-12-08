# Farm to Table

Paste a semi-formatted ingredient list, and this local app looks each item up
at your Safeway store or Costco warehouse, then sorts the list by physical
aisle or department (with ingredient name as the secondary sort). Every sort
fetches live; DuckDB records the latest fetched product snapshot and timestamp,
but is never used to answer a lookup. The checklist works like Text2Shop: check
items off as you shop, add more, adjust quantities, remove individual items, or
clear checked/all. A separate **Recipes** tab stores reusable ingredient lists
in DuckDB and can add them to the shopping list.

## What it does

- Parses text the same way [Text2Shop](../Text2Shop) does: commas, new lines,
  numbered lists, bullets, checkboxes, and case-insensitive de-duplication.
  Matching Text2Shop, a line that starts with a number/quantity is not
  comma-split, so `2 cups flour, eggs` is treated as one item; put those on
  separate lines instead.
- Searches Safeway's store-scoped product search for each ingredient.
- For Costco, resolves the warehouse from a ZIP code and uses two live
  sources: the local **Same-Day** warehouse catalog for in-store items and
  Costco.com for online items. Every Costco result is tagged **In warehouse**,
  **In warehouse + online**, **Online only**, or **Warehouse only**; a
  one-click **In-store only** filter hides online-only products.
- Picks the most plausible product and records its physical aisle
  (`Aisle 16`, `Produce`, `Bakery`, etc.) or Costco department, shelf, price,
  size, and availability.
- Normalises package sizes (oz/lb/gal/fl oz/ct) and calculates a unit price:
  `$/oz` for weight, `$/fl oz` for liquids, and `$/ct` or `$/ea` for counts.
- Keeps the store's relevant search result set for each ingredient. When more
  than one product comes back, the item shows a **Compare** button with a
  side-by-side table of brands/products sorted by price per unit (lowest
  first), including product thumbnails. Everything in that table comes
  directly from the selected retailer's live search.
- **Compare stores** fetches the whole list across Safeway and Costco, shows
  per-store totals and a cheapest mix, and can apply the cheapest option per
  ingredient. A mixed-store list is grouped by store first, then by
  aisle/department.
- Product images open a full-size preview; clicking anywhere on the preview
  closes it.
- Fetches live on every sort and records the latest product snapshot in
  `data/cache.duckdb` with a `cached_at` timestamp plus the structured size,
  unit-price, and comparison fields. The database is an audit/recency record,
  not a lookup cache.
- Sorts by store location first, then ingredient name.
- Supports checking items off, adding more, removing individual items, clearing
  checked items, and clearing the whole list. Checklist state is saved in
  `localStorage`.
- Each item has a quantity stepper. `+`/`−` change the count without another
  lookup request; when the count is 1 the `−` becomes a trash can that removes
  the item. The summary shows an estimated total and each row shows its line
  total when quantity is above 1.
- Saves reusable recipes (name + semi-formatted ingredients) in a DuckDB
  `recipes` table. The **Recipes** tab can create, edit, delete, and add a
  recipe's ingredients to the shopping list. The shopping list can also be
  saved as a recipe.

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
COSTCO_ZIP=00000
```

The Safeway store id/address are resolved from that page automatically. The
Costco ZIP resolves the nearest warehouse and its Same-Day catalog. Keep your
real ZIP only in the gitignored `.env`; `.env.example` contains a placeholder.
See `.env.example` for optional overrides.

## Recipes

The **Recipes** tab stores each recipe as a name plus the same semi-formatted
ingredient text the shopping list accepts. Recipes live in the `recipes` table
in the same DuckDB file as the fetch snapshots (`recipe_id`, `name`,
`ingredients`, `created_at`, `updated_at`).

- **New recipe** opens the editor.
- **Add to list** switches to the shopping tab and appends the recipe's
  ingredients to the current list (or starts a new list if it is empty).
- **Save as recipe** on the shopping list opens the recipe editor prefilled
  with the current ingredient names.
- Recipes are stored in DuckDB; the shopping list's checked state and
  quantities are still stored in browser `localStorage`.

## Costco

Select **Costco** in the retailer picker. Configure `COSTCO_ZIP` in `.env`;
the app resolves the nearest warehouse (for example, the warehouse number
behind `COSTCO_ZIP`) and uses it for every lookup.

- **In-warehouse assortment:** the local Costco Same-Day storefront exposes
  the warehouse's actual grocery catalog, including fresh eggs, milk, produce,
  meat, and bakery items. Each result carries a local price, stock level,
  category, and image.
- **Online catalog:** Costco.com's product GraphQL supplies online prices and
  the `programTypes` channels. `InWarehouse` means the product is carried in
  physical warehouses; the absence of it means the product is online-only.
- **Channel badges:** **In warehouse**, **In warehouse + online**,
  **Online only**, and **Warehouse only** are shown on every row. Use the
  **In-store only** toggle to hide online-only results while you plan a
  warehouse trip.
- **Grouping:** Costco does not publish aisle numbers, so rows are grouped by
  department/category (Dairy & Eggs, Produce, Meat & Seafood, Pantry & Dry
  Goods, etc.) instead of aisle. The sort button changes to **Sort by
  department**.
- **Prices:** Same-Day prices are the prices shown by Costco Same-Day (which
  may differ from the shelf price), while online-only prices come from
  Costco.com. Only Same-Day items have local stock levels; online-only items
  show no local stock.
- **Fallback:** if Same-Day is unavailable, the app still searches the
  Costco.com catalog and marks products that are sold in warehouses.

The Costco.com product-name index is built from Costco's public product
sitemap. It is refreshed every `COSTCO_INDEX_TTL_DAYS` days; the index only
maps names to product IDs and is never used to answer price/stock lookups.
The Same-Day and Costco.com endpoints are undocumented browser-facing
services and can change or rate-limit requests.

## Comparing products

Each live lookup saves the relevant result list for that query in the snapshot
row's `alternatives` JSON column. The UI adds a **Compare N** button when the
search returned more than one product.

The comparison dialog shows every relevant result, with a product thumbnail,
name, size, price, unit price, aisle/department, stock, and (for Costco) an
**In warehouse** / **Online only** badge. Thumbnails can be clicked for the
same full-size preview as the main item image. Rows are sorted by unit price
ascending; products without a computable unit price go last. The matcher's
current pick is highlighted as **Selected**. To use a different product (for
example unsalted instead of salted butter), click **Use this** on that row:
the list item swaps to that product's name, price, size, aisle, and image. The
choice is saved in your browser alongside the checklist and quantities; the
next live sort re-runs the matcher.

Candidate counts follow `SAFEWAY_SEARCH_ROWS` (default `8`) for Safeway and
`COSTCO_SEARCH_ROWS` / `COSTCO_ONLINE_CANDIDATES` (default `12` each) for
Costco; raise them for more brands per comparison.

Because every lookup is live, comparisons always come from the current
retailer results; there is no stale-cache state to clear.

## Comparing stores

The **Compare stores** button in the list actions fetches the current
ingredient list live from every configured retailer and opens a cross-store
table:

- One row per ingredient, with columns for **Safeway**, **Costco warehouse**,
  and **Costco online**.
- Each cell shows the store's best matching product, price, unit price, and
  channel. The cheapest comparable option is highlighted as **Best price**.
  Cells that only partially match the ingredient are marked **Partial match**
  so a different brand is not mistaken for an exact match.
- The summary shows an estimated total for each store and a **Cheapest mix**
  total based on the current quantities.
- **Use cheapest mix** applies the best exact match per ingredient; items with
  only a partial match are skipped so a different brand is not selected
  automatically. The shopping list then becomes mixed-store and is grouped by
  store first, then by aisle/department. **Shop** switches the whole list back
  to one retailer.
- Per-item **Compare** dialogs gain a **Store** column and a **Compare all
  stores** button, so you can inspect and choose any option across stores.

The comparison runs both retailers in parallel. Because it is live, a long
list can take a minute on the first run; the Costco sitemap index is cached
after the first lookup.

## Command-line scripts

Use these if you want the aisle-sorting behaviour without the UI:

```bash
# Sort a list; values can be passed as one quoted string
.venv/bin/python scripts/search.py "milk, eggs, bread, lasagna noodles"

# Or read from a file / stdin
.venv/bin/python scripts/search.py --file list.txt
cat list.txt | .venv/bin/python scripts/search.py --file -

# Costco instead of Safeway
.venv/bin/python scripts/search.py --retailer costco "milk, eggs, bread"

# Inspect the last-fetch snapshot table
.venv/bin/python scripts/cache_info.py --retailer costco
```

`search.py --json` prints raw JSON for scripting. `refresh_cache.py` remains as
an optional maintenance command for re-fetching snapshot rows older than
`CACHE_TTL_DAYS`; it is not needed for normal usage because the UI always
fetches live. All three scripts accept `--retailer safeway|costco`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The tests cover the Text2Shop parser port, aisle/department sorting, product
matching, Costco channel classification, Same-Day option parsing, sitemap
parsing, cross-store comparison merging and best-price selection,
package-size normalisation (including multipacks), unit-price math,
comparison sorting and snapshot persistence, always-live lookups, DuckDB
upserts, recipe CRUD and validation, and the recipe JSON API without hitting
the network.

## How the fetch snapshot works

Each row is keyed by `retailer + store_id + normalised ingredient`, so `Milk`,
`milk`, and `  MILK ` share one snapshot entry while Safeway and Costco rows
stay separate. The row stores the latest fetched product, a canonical size
quantity and unit (`size_quantity` / `size_unit`), the derived
`price_per_unit` / `price_per_unit_label`, an `alternatives` JSON list, the
retailer/channel fields (`in_store`, `online_only`, `warehouse_only`,
`channel`, `product_url`), and `cached_at` (the most recent successful fetch
time).

The same DuckDB file also holds the `recipes` table. It is created
automatically alongside `ingredient_cache`, so existing databases pick it up
without a migration step.

On every lookup:

1. The app queries the selected retailer live for every ingredient.
2. It upserts the latest product snapshot and sets `cached_at` to the current
   time. The UI never reads these rows back during a lookup.
3. If a live search fails, the item is shown as an error and the previous
   snapshot/timestamp is left untouched.

The optional `refresh_cache.py` command uses the same live fetch path to
re-fetch snapshot rows older than `CACHE_TTL_DAYS`; it does not affect how the
UI performs lookups.

## Sort order

Locations sort as:

1. Named perimeter departments in `LOCATION_ORDER` (default starts with
   Produce, Bakery, Deli, Meat & Seafood, Seafood, Floral, Pharmacy, then the
   Costco departments).
2. Numbered aisles numerically (`Aisle 2` before `Aisle 16`).
3. Anything else alphabetically, last.

Costco has no aisle numbers, so its rows use departments such as Dairy & Eggs,
Produce, Meat & Seafood, Frozen Foods, Pantry & Dry Goods, Paper & Cleaning,
Health & Personal Care, Pets, and Home & Kitchen.

Within the same location, ingredients sort alphabetically by name. Adjust the
perimeter order with:

```dotenv
LOCATION_ORDER=Bakery,Produce,Deli,Meat & Seafood
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SAFEWAY_STORE_URL` | required for Safeway | Local Safeway store page used to resolve store id/address (set in `.env`) |
| `SAFEWAY_STORE_ID` | resolved from page | Optional fallback store id |
| `COSTCO_ZIP` | required for Costco | ZIP used to resolve the nearest Costco warehouse and Same-Day catalog |
| `COSTCO_WAREHOUSE_ID` | resolved from ZIP | Optional pinned Costco warehouse number for Costco.com (Same-Day still follows `COSTCO_ZIP`) |
| `COSTCO_SAME_DAY` | `true` | Use the local Same-Day warehouse catalog |
| `COSTCO_ONLINE` | `true` | Also search the Costco.com online catalog |
| `COSTCO_SEARCH_ROWS` | `12` | Same-Day search page size |
| `COSTCO_ONLINE_CANDIDATES` | `12` | Costco.com candidates enriched per ingredient |
| `COSTCO_INDEX_TTL_DAYS` | `7` | Days before the Costco.com sitemap index is refreshed |
| `CACHE_TTL_DAYS` | `30` | Snapshot age used by the optional `refresh_cache.py` maintenance script |
| `LOCATION_ORDER` | Produce/Bakery/…/Pharmacy + Costco departments | Named department sort order |
| `FARM_TO_TABLE_DB_PATH` | `data/cache.duckdb` | DuckDB file location |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Local server binding |
| `SAFEWAY_REQUEST_DELAY_SECONDS` | `0.2` | Delay between live Safeway searches |
| `SAFEWAY_SEARCH_ROWS` | `8` | Safeway candidate products fetched per ingredient |
| `SAFEWAY_CHANNEL` | `pickup` | Passed through to the Safeway search |
| `SAFEWAY_SUBSCRIPTION_KEY` | public browser key | Override if Safeway rotates it |
| `COSTCO_REQUEST_DELAY_SECONDS` | `0.25` | Delay between Costco sitemap/warehouse requests |

## Notes and limitations

- One store per retailer is supported: the Safeway store from
  `SAFEWAY_STORE_URL` and the Costco warehouse resolved from `COSTCO_ZIP`.
- The Safeway, Costco Same-Day, and Costco.com endpoints are undocumented and
  browser-facing. The bundled client identifiers are public values from the
  retailers' own web assets (not user secrets), but they can rotate or the
  endpoints can change. The app surfaces network failures rather than
  crashing.
- The matcher requires the product name to share meaningful tokens with the
  ingredient and prefers the requested product type as the head noun. It picks
  one product per ingredient automatically; the matched product name is always
  shown in the UI so you can spot a bad match.
- Aisles, departments, prices, and availability are store data and can change.
  Re-sort the list to fetch fresh live results if something looks off.
- Costco Same-Day prices are not guaranteed to equal warehouse shelf prices,
  and Costco does not publish aisle numbers. Use the channel badges and the
  **In-store only** filter to decide what to buy in the warehouse.
- This is a local personal tool, not affiliated with Safeway/Albertsons,
  Costco, or Instacart.

### Rate limiting

The endpoint is fronted by Imperva/Akamai and does not advertise rate limits
via `x-ratelimit-*` or `Retry-After` headers. A one-off probe on 2026-12-07
made 52 requests against store 1234:

- 20 sequential requests with 100 ms gaps — all HTTP 200
- 12 concurrent requests — all HTTP 200
- 20 sequential requests with no delay — all HTTP 200
- Median latency was about 0.55 s; no 429/403 responses were seen

The app still paces live searches with `SAFEWAY_REQUEST_DELAY_SECONDS=0.2`.
Increase that value for large lists, or if Safeway starts throttling.

## Layout

```text
app/          Flask API, DuckDB snapshots + recipes, Safeway/Costco search, parser, business logic
web/          Vanilla HTML/CSS/JS UI served by Flask
scripts/      search, refresh, and cache-info CLI commands
tests/        unittest suite
data/         DuckDB file (gitignored, created on first use)
run.py        Local web server entry point
```
