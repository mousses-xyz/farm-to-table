const els = {
  text: document.getElementById("ingredients"),
  sortBtn: document.getElementById("sort-btn"),
  refreshBtn: document.getElementById("refresh-btn"),
  storeLine: document.getElementById("store-line"),
  status: document.getElementById("status"),
  results: document.getElementById("results"),
  summary: document.getElementById("summary"),
  groups: document.getElementById("groups"),
  parseHint: document.getElementById("parse-hint"),
};

const DRAFT_KEY = "farm-to-table-draft";
let lastText = "";
let busy = false;
let cacheStats = null;

// Direct port of Text2Shop's parser so pasted text behaves identically here.
function parseText(input) {
  const lines = input
    .split(/[\n\r]+/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0);

  const items = [];

  for (const line of lines) {
    let cleaned = line
      .replace(/^[\d]+[.):\-]\s*/, "")
      .replace(/^[-*•●○◦▪▸►]\s*/, "")
      .replace(/^\[\s*[xX]?\s*\]\s*/, "")
      .trim();

    if (!cleaned) continue;

    if (cleaned.includes(",") && !cleaned.match(/^\d+[xX]?\s/)) {
      const subItems = cleaned
        .split(",")
        .map((item) => item.trim())
        .filter((item) => item.length > 0);
      if (subItems.length > 1) {
        items.push(...subItems);
        continue;
      }
    }

    items.push(cleaned);
  }

  const seen = new Set();
  return items.filter((item) => {
    const lower = item.toLowerCase();
    if (seen.has(lower)) return false;
    seen.add(lower);
    return true;
  });
}

function plural(count, singular, pluralForm = `${singular}s`) {
  return count === 1 ? singular : pluralForm;
}

function text(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value !== undefined) element.textContent = value;
  return element;
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatAge(days) {
  if (days === null || days === undefined) return "";
  if (days <= 0) return "today";
  return `${days} ${plural(days, "day")} old`;
}

function showStatus(kind, message) {
  els.status.hidden = false;
  els.status.className = `status ${kind}`;
  els.status.textContent = message;
}

function updateHint() {
  const count = parseText(els.text.value).length;
  els.sortBtn.disabled = busy || count === 0;
  if (count > 0) {
    els.parseHint.textContent = `${count} ${plural(
      count,
      "ingredient"
    )} detected. Commas or new lines. List numbering and bullets are fine.`;
  } else {
    els.parseHint.textContent =
      "Commas or new lines. List numbering and bullets are fine.";
  }
}

function setBusy(value) {
  busy = value;
  els.text.disabled = value;
  els.refreshBtn.disabled = value;
  updateHint();
}

function updateRefreshLabel() {
  if (busy) return;
  const stale = cacheStats ? cacheStats.stale : 0;
  const ttl = cacheStats ? cacheStats.ttl_days : 30;
  els.refreshBtn.textContent =
    stale > 0 ? `Refresh cache (${stale} stale)` : "Refresh cache";
  els.refreshBtn.title =
    stale > 0
      ? `${stale} cached ${plural(
          stale,
          "result"
        )} older than ${ttl} days can be refreshed.`
      : `Looks for cached results older than ${ttl} days.`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON responses are handled by the status check below.
  }

  if (!response.ok) {
    const message =
      (data && data.error) || `Request failed with status ${response.status}.`;
    throw new Error(message);
  }
  return data;
}

function chip(label, className = "") {
  return text("span", `chip ${className}`.trim(), label);
}

function renderItem(item) {
  const article = text("article", "item");
  if (item.status === "error") article.classList.add("is-error");
  if (item.stale) article.classList.add("is-stale");

  if (item.image_url) {
    const image = document.createElement("img");
    image.className = "item-image";
    image.src = item.image_url;
    image.alt = "";
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.addEventListener("error", () => image.remove());
    article.append(image);
  }

  const content = text("div", "item-content");
  content.append(text("h3", "item-name", item.ingredient));

  if (item.status === "found") {
    content.append(
      text("p", "item-product", item.product_name || "Matched product")
    );

    const meta = text("div", "item-meta");
    if (item.size) meta.append(chip(item.size));
    if (typeof item.price === "number") {
      meta.append(chip(`$${item.price.toFixed(2)}`));
    }
    if (item.in_stock === true) meta.append(chip("In stock", "good"));
    if (item.in_stock === false) meta.append(chip("Out of stock", "bad"));
    if (item.department) meta.append(chip(item.department));
    if (item.aisle_name) meta.append(chip(item.aisle_name));
    if (item.shelf_name) meta.append(chip(item.shelf_name));
    content.append(meta);
  } else if (item.status === "not_found") {
    content.append(
      text("p", "item-product", "No matching product found at this store.")
    );
  } else {
    content.append(
      text(
        "p",
        "item-product error-text",
        item.error ? `Search failed: ${item.error}` : "Search failed."
      )
    );
  }

  const meta = text("div", "item-meta");
  if (item.cached_at) {
    meta.append(chip(`Cached ${formatDate(item.cached_at)}`));
    if (typeof item.age_days === "number" && item.age_days > 0) {
      meta.append(chip(formatAge(item.age_days)));
    }
  }
  if (item.stale) meta.append(chip("Stale — refresh cache", "warn"));
  if (item.source === "live") meta.append(chip("Live search", "live"));
  if (item.source === "cache") meta.append(chip("From cache"));
  if (meta.childElementCount > 0) content.append(meta);

  article.append(content);
  return article;
}

function renderResults(data) {
  els.results.hidden = false;
  els.groups.replaceChildren();

  const summary = data.summary;
  const parts = [`${summary.total} ${plural(summary.total, "ingredient")}`];
  parts.push(`${summary.found} found`);
  if (summary.not_found) parts.push(`${summary.not_found} not found`);
  if (summary.errors) parts.push(`${summary.errors} failed`);
  if (summary.stale) parts.push(`${summary.stale} stale`);
  parts.push(`${summary.live_fetches} live ${plural(summary.live_fetches, "search", "searches")}`);
  parts.push(`${summary.cache_hits} from cache`);
  els.summary.textContent = parts.join(" · ");

  const groups = new Map();
  for (const item of data.items) {
    const location = item.aisle || item.department || "Unknown";
    if (!groups.has(location)) groups.set(location, []);
    groups.get(location).push(item);
  }

  for (const [location, items] of groups) {
    const section = text("section", "aisle-group");
    const header = text("div", "aisle-header");
    header.append(text("h2", "aisle-title", location));
    header.append(
      text(
        "span",
        "aisle-count",
        `${items.length} ${plural(items.length, "item")}`
      )
    );

    const departments = [
      ...new Set(
        items
          .map((item) => item.department)
          .filter((department) => department && department !== location)
      ),
    ];
    if (departments.length) {
      header.append(text("p", "aisle-sub", departments.join(" · ")));
    }
    section.append(header);

    const list = text("div", "item-list");
    for (const item of items) list.append(renderItem(item));
    section.append(list);
    els.groups.append(section);
  }
}

async function loadStore() {
  try {
    const data = await api("/api/store");
    els.storeLine.textContent = data.store.label;
    els.storeLine.title = data.store.url;
  } catch (error) {
    els.storeLine.textContent = "Store unavailable — check .env";
    els.storeLine.title = error.message;
  }
}

async function loadStats() {
  try {
    cacheStats = await api("/api/cache/stats");
    updateRefreshLabel();
  } catch {
    // The sort action still works even if stats cannot be read yet.
  }
}

async function submitList() {
  const value = els.text.value;
  const parsed = parseText(value);
  if (parsed.length === 0) {
    showStatus("error", "No ingredients found. Paste a list or separate items with commas.");
    return;
  }

  lastText = value;
  setBusy(true);
  els.sortBtn.textContent = "Sorting…";
  showStatus(
    "loading",
    `Looking up ${parsed.length} ${plural(parsed.length, "ingredient")} at the store…`
  );

  try {
    const data = await api("/api/lookup", {
      method: "POST",
      body: JSON.stringify({ text: value }),
    });
    renderResults(data);

    const summary = data.summary;
    const kind = summary.errors > 0 ? "warning" : "success";
    let message = `Sorted ${summary.total} ${plural(
      summary.total,
      "ingredient"
    )} by aisle. ${summary.live_fetches} live ${plural(
      summary.live_fetches,
      "search",
      "searches"
    )}, ${summary.cache_hits} from cache.`;
    if (summary.errors > 0) {
      message += ` ${summary.errors} ${plural(
        summary.errors,
        "lookup"
      )} failed; try again.`;
    }
    if (summary.stale > 0) {
      message += ` ${summary.stale} cached ${plural(
        summary.stale,
        "result"
      )} ${plural(summary.stale, "is", "are")} older than ${
        summary.ttl_days
      } days — use Refresh cache.`;
    }
    showStatus(kind, message);
    await loadStats();
  } catch (error) {
    showStatus("error", error.message);
  } finally {
    setBusy(false);
    els.sortBtn.textContent = "Sort by aisle";
    updateHint();
    updateRefreshLabel();
  }
}

async function refreshCache() {
  if (busy) return;

  setBusy(true);
  els.refreshBtn.textContent = "Refreshing…";
  showStatus("loading", "Checking the cache for results older than 30 days…");

  try {
    const data = await api("/api/refresh", {
      method: "POST",
      body: JSON.stringify({}),
    });

    let message;
    if (data.checked === 0) {
      message = `Cache is up to date — no results older than ${data.ttl_days} days.`;
    } else {
      message = `Refreshed ${data.refreshed} of ${data.checked} cached ${plural(
        data.checked,
        "result"
      )} older than ${data.ttl_days} days.`;
      if (data.failed > 0) {
        message += ` ${data.failed} failed and will be retried next time.`;
      }
    }

    if (data.refreshed > 0 && lastText) {
      const fresh = await api("/api/lookup", {
        method: "POST",
        body: JSON.stringify({ text: lastText }),
      });
      renderResults(fresh);
    }

    await loadStats();
    showStatus(data.failed > 0 ? "warning" : "success", message);
  } catch (error) {
    showStatus("error", error.message);
  } finally {
    setBusy(false);
    updateRefreshLabel();
  }
}

function init() {
  try {
    els.text.value = localStorage.getItem(DRAFT_KEY) || "";
  } catch {
    // localStorage can be unavailable in private browsing; ignore it.
  }

  els.text.addEventListener("input", () => {
    try {
      localStorage.setItem(DRAFT_KEY, els.text.value);
    } catch {
      // Ignore storage failures.
    }
    updateHint();
  });

  els.text.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      submitList();
    }
  });

  els.sortBtn.addEventListener("click", submitList);
  els.refreshBtn.addEventListener("click", refreshCache);

  setBusy(false);
  loadStore();
  loadStats();
}

init();
