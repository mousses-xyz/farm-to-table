const els = {
  inputCard: document.getElementById("input-card"),
  text: document.getElementById("ingredients"),
  sortBtn: document.getElementById("sort-btn"),
  refreshBtn: document.getElementById("refresh-btn"),
  storeLine: document.getElementById("store-line"),
  counter: document.getElementById("counter"),
  status: document.getElementById("status"),
  results: document.getElementById("results"),
  summary: document.getElementById("summary"),
  groups: document.getElementById("groups"),
  parseHint: document.getElementById("parse-hint"),
  listActions: document.getElementById("list-actions"),
  addMoreBtn: document.getElementById("add-more-btn"),
  clearCheckedBtn: document.getElementById("clear-checked-btn"),
  clearAllBtn: document.getElementById("clear-all-btn"),
  modalOverlay: document.getElementById("modal-overlay"),
  modalMessage: document.getElementById("modal-message"),
  modalCancel: document.getElementById("modal-cancel"),
  modalConfirm: document.getElementById("modal-confirm"),
};

const DRAFT_KEY = "farm-to-table-draft-v2";
const OLD_DRAFT_KEY = "farm-to-table-draft";
const ITEMS_KEY = "farm-to-table-items-v2";

const state = {
  items: [],
  summaryMeta: null,
  showInput: true,
  adding: false,
  busy: false,
  confirmAction: null,
  cacheStats: null,
};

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

function ingredientKey(value) {
  return (value || "").trim().toLowerCase().replace(/\s+/g, " ");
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

function checkedCount() {
  return state.items.filter((item) => item.checked).length;
}

function itemsText() {
  return state.items.map((item) => item.ingredient).join("\n");
}

function persistItems() {
  try {
    const meta = state.summaryMeta ? { ...state.summaryMeta } : null;
    if (meta) delete meta.restored;
    localStorage.setItem(
      ITEMS_KEY,
      JSON.stringify({ items: state.items, meta })
    );
  } catch {
    // localStorage can be unavailable; the app still works for this session.
  }
}

function persistDraft() {
  try {
    localStorage.setItem(DRAFT_KEY, els.text.value);
  } catch {
    // Ignore storage failures.
  }
}

function loadPersisted() {
  let draft = "";
  try {
    draft = localStorage.getItem(DRAFT_KEY);
    if (draft === null) {
      draft = localStorage.getItem(OLD_DRAFT_KEY) || "";
    }
  } catch {
    draft = "";
  }
  els.text.value = draft;

  let stored = null;
  try {
    stored = JSON.parse(localStorage.getItem(ITEMS_KEY) || "null");
  } catch {
    stored = null;
  }

  if (stored && Array.isArray(stored.items)) {
    const items = stored.items.filter(
      (item) =>
        item &&
        typeof item.ingredient === "string" &&
        typeof item.status === "string"
    );
    if (items.length > 0) {
      state.items = items.map((item) => ({
        ...item,
        checked: Boolean(item.checked),
      }));
      state.summaryMeta =
        stored.meta && typeof stored.meta === "object"
          ? { ...stored.meta, restored: true }
          : null;
      state.showInput = false;
      state.adding = false;
      if (draft.trim()) {
        state.showInput = true;
        state.adding = true;
      }
    }
  }
}

function updateInputVisibility() {
  els.inputCard.hidden = !state.showInput;
}

function updateSortLabel() {
  if (state.busy) return;
  els.sortBtn.textContent =
    state.adding && state.items.length > 0 ? "Add to list" : "Sort by aisle";
}

function updateHint() {
  const count = parseText(els.text.value).length;
  els.sortBtn.disabled = state.busy || count === 0;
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
  state.busy = value;
  els.text.disabled = value;
  els.refreshBtn.disabled = value;
  els.addMoreBtn.disabled = value;
  els.clearCheckedBtn.disabled = value;
  els.clearAllBtn.disabled = value;
  els.modalCancel.disabled = value;
  els.modalConfirm.disabled = value;

  if (value) {
    els.sortBtn.disabled = true;
    els.sortBtn.textContent = state.adding ? "Adding…" : "Sorting…";
  } else {
    updateSortLabel();
    updateHint();
  }
}

function updateCounter() {
  const total = state.items.length;
  els.counter.hidden = total === 0;
  els.counter.textContent = `${checkedCount()}/${total}`;
}

function updateActions() {
  const total = state.items.length;
  const checked = checkedCount();

  els.listActions.hidden = total === 0;
  els.addMoreBtn.hidden = total === 0;
  els.clearCheckedBtn.hidden = total === 0 || checked === 0;
  els.clearCheckedBtn.textContent = `Clear checked (${checked})`;
  els.clearAllBtn.hidden = total === 0;

  for (const button of [
    els.addMoreBtn,
    els.clearCheckedBtn,
    els.clearAllBtn,
  ]) {
    button.disabled = state.busy;
  }
}

function updateRefreshLabel() {
  if (state.busy) return;
  const stale = state.cacheStats ? state.cacheStats.stale : 0;
  const ttl = state.cacheStats ? state.cacheStats.ttl_days : 30;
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

function renderSummary() {
  if (state.items.length === 0) {
    els.summary.textContent = "";
    return;
  }

  const total = state.items.length;
  const found = state.items.filter((item) => item.status === "found").length;
  const notFound = state.items.filter(
    (item) => item.status === "not_found"
  ).length;
  const errors = state.items.filter((item) => item.status === "error").length;
  const stale = state.items.filter((item) => item.stale).length;
  const checked = checkedCount();

  const parts = [`${total} ${plural(total, "ingredient")}`, `${found} found`];
  if (notFound) parts.push(`${notFound} not found`);
  if (errors) parts.push(`${errors} failed`);
  if (stale) parts.push(`${stale} stale`);
  if (checked) parts.push(`${checked} checked`);

  if (state.summaryMeta && !state.summaryMeta.restored) {
    const live = Number(state.summaryMeta.live_fetches) || 0;
    const cached = Number(state.summaryMeta.cache_hits) || 0;
    parts.push(`${live} live ${plural(live, "search", "searches")}`);
    parts.push(`${cached} from cache`);
  }

  els.summary.textContent = parts.join(" · ");
}

function chip(label, className = "") {
  return text("span", `chip ${className}`.trim(), label);
}

function renderItem(item) {
  const article = text("article", "item");
  if (item.checked) article.classList.add("checked");
  if (item.status === "error") article.classList.add("is-error");
  if (item.stale) article.classList.add("is-stale");

  const label = text("label", "item-label");

  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.className = "item-checkbox";
  checkbox.checked = Boolean(item.checked);
  checkbox.setAttribute("aria-label", `Toggle ${item.ingredient}`);
  checkbox.addEventListener("change", () => {
    item.checked = checkbox.checked;
    article.classList.toggle("checked", item.checked);
    persistItems();
    updateCounter();
    updateActions();
    renderSummary();
  });
  label.append(checkbox, text("span", "checkmark"));

  if (item.image_url) {
    const image = document.createElement("img");
    image.className = "item-image";
    image.src = item.image_url;
    image.alt = "";
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.addEventListener("error", () => image.remove());
    label.append(image);
  }

  const content = text("span", "item-content");
  content.append(text("span", "item-name", item.ingredient));

  const meta = text("span", "item-meta");

  if (item.status === "found") {
    content.append(
      text("span", "item-product", item.product_name || "Matched product")
    );
    if (item.size) meta.append(chip(item.size));
    if (typeof item.price === "number") {
      meta.append(chip(`$${item.price.toFixed(2)}`));
    }
    if (item.price_per_unit_display) {
      meta.append(chip(item.price_per_unit_display, "unit-price"));
    }
    if (item.in_stock === true) meta.append(chip("In stock", "good"));
    if (item.in_stock === false) meta.append(chip("Out of stock", "bad"));
    if (item.department) meta.append(chip(item.department));
    if (item.aisle_name) meta.append(chip(item.aisle_name));
    if (item.shelf_name) meta.append(chip(item.shelf_name));
  } else if (item.status === "not_found") {
    content.append(
      text("span", "item-product", "No matching product found at this store.")
    );
  } else {
    content.append(
      text(
        "span",
        "item-product error-text",
        item.error ? `Search failed: ${item.error}` : "Search failed."
      )
    );
  }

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

  label.append(content);
  article.append(label);

  const remove = text("button", "item-remove", "×");
  remove.type = "button";
  remove.setAttribute("aria-label", `Remove ${item.ingredient}`);
  remove.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    removeItem(item);
  });
  article.append(remove);

  return article;
}

function renderResults() {
  if (state.items.length === 0) {
    els.results.hidden = true;
    els.groups.replaceChildren();
    els.summary.textContent = "";
    updateCounter();
    updateActions();
    return;
  }

  els.results.hidden = false;
  els.groups.replaceChildren();

  const groups = new Map();
  for (const item of state.items) {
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

  renderSummary();
  updateCounter();
  updateActions();
}

function removeItem(item) {
  const index = state.items.indexOf(item);
  if (index === -1) return;

  state.items.splice(index, 1);

  if (state.items.length === 0) {
    state.summaryMeta = null;
    state.showInput = true;
    state.adding = false;
  }

  persistItems();
  updateInputVisibility();
  updateSortLabel();
  renderResults();
  updateHint();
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
    state.cacheStats = await api("/api/cache/stats");
    updateRefreshLabel();
  } catch {
    // The sort action still works even if stats cannot be read yet.
  }
}

async function handleSubmit() {
  const draft = els.text.value;
  const parsed = parseText(draft);
  if (parsed.length === 0) {
    showStatus(
      "error",
      "No ingredients found. Paste a list or separate items with commas."
    );
    return;
  }

  const appending = state.adding && state.items.length > 0;
  const combined = appending ? `${itemsText()}\n${draft}` : draft;
  const checkedByKey = new Map(
    state.items.map((item) => [ingredientKey(item.ingredient), item.checked])
  );

  setBusy(true);
  showStatus(
    "loading",
    appending
      ? `Adding ${parsed.length} ${plural(
          parsed.length,
          "ingredient"
        )} to the list…`
      : `Looking up ${parsed.length} ${plural(
          parsed.length,
          "ingredient"
        )} at the store…`
  );

  try {
    const data = await api("/api/lookup", {
      method: "POST",
      body: JSON.stringify({ text: combined }),
    });

    state.items = data.items.map((item) => ({
      ...item,
      checked: checkedByKey.get(ingredientKey(item.ingredient)) || false,
    }));
    state.summaryMeta = { ...data.summary, restored: false };
    state.showInput = false;
    state.adding = false;
    els.text.value = "";
    persistDraft();
    persistItems();
    updateInputVisibility();
    updateSortLabel();
    renderResults();

    const summary = data.summary;
    const kind = summary.errors > 0 ? "warning" : "success";
    let message = appending
      ? `Added ${parsed.length} ${plural(
          parsed.length,
          "ingredient"
        )}. ${summary.total} total, sorted by aisle.`
      : `Sorted ${summary.total} ${plural(
          summary.total,
          "ingredient"
        )} by aisle.`;
    message += ` ${summary.live_fetches} live ${plural(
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
    updateSortLabel();
    updateHint();
    updateInputVisibility();
  }
}

function startAddMore() {
  if (!state.items.length || state.busy) return;
  state.adding = true;
  state.showInput = true;
  updateInputVisibility();
  updateSortLabel();
  updateHint();
  els.text.focus();
  els.inputCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

function openConfirm(action) {
  if (state.busy) return;

  const checked = checkedCount();
  const total = state.items.length;
  if (action === "clearChecked" && checked === 0) return;
  if (action === "clearAll" && total === 0) return;

  state.confirmAction = action;
  els.modalMessage.textContent =
    action === "clearChecked"
      ? `Remove ${checked} checked ${plural(checked, "item")}?`
      : `Remove all ${total} ${plural(total, "item")}?`;
  els.modalOverlay.hidden = false;
  els.modalCancel.focus();
}

function closeConfirm() {
  state.confirmAction = null;
  els.modalOverlay.hidden = true;
}

function confirmAction() {
  const action = state.confirmAction;
  if (!action) return;

  if (action === "clearChecked") {
    state.items = state.items.filter((item) => !item.checked);
    if (state.items.length === 0) {
      state.summaryMeta = null;
      state.showInput = true;
      state.adding = false;
    }
  } else if (action === "clearAll") {
    state.items = [];
    state.summaryMeta = null;
    state.showInput = true;
    state.adding = false;
    els.text.value = "";
    persistDraft();
  }

  persistItems();
  closeConfirm();
  updateInputVisibility();
  updateSortLabel();
  renderResults();
  updateHint();
}

async function refreshCache() {
  if (state.busy) return;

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

    if (data.refreshed > 0 && state.items.length > 0) {
      const checkedByKey = new Map(
        state.items.map((item) => [ingredientKey(item.ingredient), item.checked])
      );
      const fresh = await api("/api/lookup", {
        method: "POST",
        body: JSON.stringify({ text: itemsText() }),
      });
      state.items = fresh.items.map((item) => ({
        ...item,
        checked: checkedByKey.get(ingredientKey(item.ingredient)) || false,
      }));
      state.summaryMeta = { ...fresh.summary, restored: false };
      persistItems();
      renderResults();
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
  loadPersisted();

  els.text.addEventListener("input", () => {
    persistDraft();
    updateHint();
  });

  els.text.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      handleSubmit();
    }
  });

  els.sortBtn.addEventListener("click", handleSubmit);
  els.refreshBtn.addEventListener("click", refreshCache);
  els.addMoreBtn.addEventListener("click", startAddMore);
  els.clearCheckedBtn.addEventListener("click", () =>
    openConfirm("clearChecked")
  );
  els.clearAllBtn.addEventListener("click", () => openConfirm("clearAll"));
  els.modalCancel.addEventListener("click", closeConfirm);
  els.modalConfirm.addEventListener("click", confirmAction);
  els.modalOverlay.addEventListener("click", (event) => {
    if (event.target === els.modalOverlay) closeConfirm();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !els.modalOverlay.hidden) closeConfirm();
  });

  setBusy(false);
  updateInputVisibility();
  updateSortLabel();
  updateHint();
  updateCounter();
  updateActions();
  renderResults();
  loadStore();
  loadStats();
}

init();
