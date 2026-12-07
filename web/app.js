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
  saveRecipeBtn: document.getElementById("save-recipe-btn"),
  addMoreBtn: document.getElementById("add-more-btn"),
  clearCheckedBtn: document.getElementById("clear-checked-btn"),
  clearAllBtn: document.getElementById("clear-all-btn"),
  modalOverlay: document.getElementById("modal-overlay"),
  modalMessage: document.getElementById("modal-message"),
  modalCancel: document.getElementById("modal-cancel"),
  modalConfirm: document.getElementById("modal-confirm"),
  compareOverlay: document.getElementById("compare-overlay"),
  compareTitle: document.getElementById("compare-title"),
  compareSubtitle: document.getElementById("compare-subtitle"),
  compareBody: document.getElementById("compare-body"),
  compareClose: document.getElementById("compare-close"),
  imageOverlay: document.getElementById("image-overlay"),
  imagePreview: document.getElementById("image-preview"),
  tabShopping: document.getElementById("tab-shopping"),
  tabRecipes: document.getElementById("tab-recipes"),
  shoppingPanel: document.getElementById("shopping-panel"),
  recipesPanel: document.getElementById("recipes-panel"),
  newRecipeBtn: document.getElementById("new-recipe-btn"),
  recipeForm: document.getElementById("recipe-form"),
  recipeFormTitle: document.getElementById("recipe-form-title"),
  recipeId: document.getElementById("recipe-id"),
  recipeName: document.getElementById("recipe-name"),
  recipeIngredients: document.getElementById("recipe-ingredients"),
  recipeSaveBtn: document.getElementById("recipe-save-btn"),
  recipeCancelBtn: document.getElementById("recipe-cancel-btn"),
  recipeFormHint: document.getElementById("recipe-form-hint"),
  recipesStatus: document.getElementById("recipes-status"),
  recipeList: document.getElementById("recipe-list"),
  recipesEmpty: document.getElementById("recipes-empty"),
};

const DRAFT_KEY = "farm-to-table-draft-v2";
const OLD_DRAFT_KEY = "farm-to-table-draft";
const ITEMS_KEY = "farm-to-table-items-v2";
const TAB_KEY = "farm-to-table-tab-v1";
const MAX_QUANTITY = 99;

const state = {
  items: [],
  summaryMeta: null,
  showInput: true,
  adding: false,
  busy: false,
  confirmAction: null,
  cacheStats: null,
  activeTab: "shopping",
  recipes: [],
  recipesLoaded: false,
  recipeEditingId: null,
  recipeBusy: false,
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

function itemQuantity(item) {
  const quantity = Number(item && item.quantity);
  if (!Number.isFinite(quantity) || quantity < 1) return 1;
  return Math.min(MAX_QUANTITY, Math.floor(quantity));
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

function button(className, label) {
  const element = text("button", className, label);
  element.type = "button";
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

function showRecipesStatus(kind, message) {
  els.recipesStatus.hidden = false;
  els.recipesStatus.className = `status ${kind}`;
  els.recipesStatus.textContent = message;
}

function hideRecipesStatus() {
  els.recipesStatus.hidden = true;
  els.recipesStatus.textContent = "";
}

function checkedCount() {
  return state.items.filter((item) => item.checked).length;
}

function itemsText() {
  return state.items.map((item) => item.ingredient).join("\n");
}

function estimatedTotal() {
  return state.items.reduce((total, item) => {
    if (item.status !== "found" || typeof item.price !== "number") return total;
    return total + item.price * itemQuantity(item);
  }, 0);
}

function preserveItemState(items) {
  const checkedByKey = new Map(
    state.items.map((item) => [ingredientKey(item.ingredient), item.checked])
  );
  const quantityByKey = new Map(
    state.items.map((item) => [ingredientKey(item.ingredient), itemQuantity(item)])
  );

  return items.map((item) => {
    const key = ingredientKey(item.ingredient);
    return {
      ...item,
      checked: checkedByKey.get(key) || false,
      quantity: quantityByKey.get(key) || 1,
    };
  });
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
        quantity: itemQuantity(item),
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
  els.saveRecipeBtn.disabled = value;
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
  els.saveRecipeBtn.hidden = total === 0;
  els.addMoreBtn.hidden = total === 0;
  els.clearCheckedBtn.hidden = total === 0 || checked === 0;
  els.clearCheckedBtn.textContent = `Clear checked (${checked})`;
  els.clearAllBtn.hidden = total === 0;

  for (const control of [
    els.saveRecipeBtn,
    els.addMoreBtn,
    els.clearCheckedBtn,
    els.clearAllBtn,
  ]) {
    control.disabled = state.busy;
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
  const totalPrice = estimatedTotal();

  const parts = [`${total} ${plural(total, "ingredient")}`, `${found} found`];
  if (notFound) parts.push(`${notFound} not found`);
  if (errors) parts.push(`${errors} failed`);
  if (stale) parts.push(`${stale} stale`);
  if (checked) parts.push(`${checked} checked`);
  if (totalPrice > 0) parts.push(`est. $${totalPrice.toFixed(2)}`);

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

function makeIcon(kind) {
  const wrapper = text("span", "stepper-icon");
  wrapper.setAttribute("aria-hidden", "true");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");

  const paths =
    kind === "plus"
      ? ["M12 5v14", "M5 12h14"]
      : kind === "minus"
        ? ["M5 12h14"]
        : [
            "M3 6h18",
            "M8 6V4h8v2",
            "M6 6l1 14h10l1-14",
            "M10 10v6",
            "M14 10v6",
          ];

  for (const definition of paths) {
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", definition);
    svg.append(path);
  }

  wrapper.append(svg);
  return wrapper;
}

function setStepperIcon(target, kind) {
  target.replaceChildren(makeIcon(kind));
}

function numericOrNull(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function compareSort(left, right) {
  const leftUnit = numericOrNull(left.price_per_unit);
  const rightUnit = numericOrNull(right.price_per_unit);
  if (leftUnit === null && rightUnit !== null) return 1;
  if (leftUnit !== null && rightUnit === null) return -1;
  if (leftUnit !== null && rightUnit !== null && leftUnit !== rightUnit) {
    return leftUnit - rightUnit;
  }

  const leftPrice = numericOrNull(left.price);
  const rightPrice = numericOrNull(right.price);
  if (leftPrice === null && rightPrice !== null) return 1;
  if (leftPrice !== null && rightPrice === null) return -1;
  if (leftPrice !== null && rightPrice !== null && leftPrice !== rightPrice) {
    return leftPrice - rightPrice;
  }

  return String(left.product_name || "").localeCompare(
    String(right.product_name || "")
  );
}

function openCompare(item) {
  const alternatives = Array.isArray(item.alternatives)
    ? [...item.alternatives]
    : [];
  if (alternatives.length === 0) return;

  alternatives.sort(compareSort);
  const selectedPid = item.pid === null || item.pid === undefined
    ? null
    : String(item.pid);

  els.compareTitle.textContent = `Compare ${item.ingredient}`;
  els.compareSubtitle.textContent = `${alternatives.length} Safeway search ${plural(
    alternatives.length,
    "result"
  )} · sorted by price per unit, lowest first`;
  els.compareBody.replaceChildren();

  const scroll = text("div", "compare-scroll");
  const table = document.createElement("table");
  table.className = "compare-table";

  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of [
    "Product",
    "Size",
    "Price",
    "Unit price",
    "Location",
    "Stock",
  ]) {
    headRow.append(text("th", "", label));
  }
  head.append(headRow);

  const body = document.createElement("tbody");
  const lowestIndex = alternatives.findIndex(
    (option) => numericOrNull(option.price_per_unit) !== null
  );

  alternatives.forEach((option, index) => {
    const row = document.createElement("tr");
    const optionPid =
      option.pid === null || option.pid === undefined
        ? null
        : String(option.pid);
    const selected = selectedPid !== null && optionPid === selectedPid;
    if (selected) row.classList.add("is-selected");

    const productCell = document.createElement("td");
    productCell.className = "compare-product";
    productCell.append(
      text("span", "compare-name", option.product_name || "Unnamed product")
    );

    const badges = text("div", "compare-badges");
    if (selected) badges.append(chip("Selected", "good"));
    if (index === lowestIndex) badges.append(chip("Lowest unit price", "good"));
    if (badges.childElementCount > 0) productCell.append(badges);
    row.append(productCell);

    row.append(text("td", "", option.size || "—"));
    row.append(
      text(
        "td",
        "",
        typeof option.price === "number" ? `$${option.price.toFixed(2)}` : "—"
      )
    );
    row.append(
      text("td", "compare-unit", option.price_per_unit_display || "—")
    );

    const locations = [];
    for (const value of [option.aisle, option.department]) {
      if (
        value &&
        !locations.some(
          (existing) =>
            String(existing).toLowerCase() === String(value).toLowerCase()
        )
      ) {
        locations.push(value);
      }
    }
    row.append(text("td", "", locations.join(" · ") || "—"));
    row.append(
      text(
        "td",
        "",
        option.in_stock === true
          ? "In stock"
          : option.in_stock === false
            ? "Out of stock"
            : "—"
      )
    );

    body.append(row);
  });

  table.append(head, body);
  scroll.append(table);
  els.compareBody.append(scroll);
  els.compareOverlay.hidden = false;
  els.compareClose.focus();
}

function closeCompare() {
  els.compareOverlay.hidden = true;
  els.compareBody.replaceChildren();
}

function openImagePreview(src, alt) {
  if (!src) return;
  els.imagePreview.src = src;
  els.imagePreview.alt = alt || "Product image";
  els.imageOverlay.hidden = false;
  els.imageOverlay.focus();
}

function closeImagePreview() {
  if (els.imageOverlay.hidden) return;
  els.imageOverlay.hidden = true;
  els.imagePreview.removeAttribute("src");
  els.imagePreview.alt = "";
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
    const imageLabel = item.product_name || item.ingredient;
    const image = document.createElement("img");
    image.className = "item-image";
    image.src = item.image_url;
    image.alt = imageLabel;
    image.loading = "lazy";
    image.referrerPolicy = "no-referrer";
    image.tabIndex = 0;
    image.setAttribute("role", "button");
    image.setAttribute("aria-label", `Enlarge image of ${imageLabel}`);
    image.title = "Click to enlarge";
    image.addEventListener("error", () => image.remove());
    image.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openImagePreview(item.image_url, imageLabel);
    });
    image.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      event.stopPropagation();
      openImagePreview(item.image_url, imageLabel);
    });
    label.append(image);
  }

  const content = text("span", "item-content");
  content.append(text("span", "item-name", item.ingredient));

  const meta = text("span", "item-meta");
  let totalChip = null;

  if (item.status === "found") {
    content.append(
      text("span", "item-product", item.product_name || "Matched product")
    );
    if (item.size) meta.append(chip(item.size));
    if (typeof item.price === "number") {
      meta.append(chip(`$${item.price.toFixed(2)}`));
      totalChip = chip("", "line-total");
      totalChip.title = `${itemQuantity(item)} × $${item.price.toFixed(
        2
      )} each`;
      meta.append(totalChip);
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

  const controls = text("div", "item-controls");
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", `${item.ingredient} quantity`);

  const decrease = button("stepper-btn");
  const quantityValue = text("span", "stepper-value", String(itemQuantity(item)));
  quantityValue.setAttribute("aria-live", "polite");
  const increase = button("stepper-btn");
  controls.append(decrease, quantityValue, increase);

  function paintQuantity() {
    const quantity = itemQuantity(item);
    quantityValue.textContent = String(quantity);
    setStepperIcon(decrease, quantity <= 1 ? "trash" : "minus");
    setStepperIcon(increase, "plus");
    decrease.classList.toggle("is-trash", quantity <= 1);
    decrease.setAttribute(
      "aria-label",
      quantity <= 1
        ? `Remove ${item.ingredient}`
        : `Decrease ${item.ingredient} quantity`
    );
    decrease.title =
      quantity <= 1 ? `Remove ${item.ingredient}` : "Decrease quantity";
    increase.setAttribute(
      "aria-label",
      `Increase ${item.ingredient} quantity`
    );
    increase.title = "Increase quantity";
    increase.disabled = quantity >= MAX_QUANTITY;
    if (totalChip && typeof item.price === "number") {
      totalChip.hidden = quantity <= 1;
      totalChip.textContent = `$${(item.price * quantity).toFixed(2)} total`;
      totalChip.title = `${quantity} × $${item.price.toFixed(2)} each`;
    }
  }

  decrease.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (itemQuantity(item) <= 1) {
      removeItem(item);
      return;
    }
    item.quantity = itemQuantity(item) - 1;
    persistItems();
    paintQuantity();
    renderSummary();
    updateActions();
  });

  increase.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    item.quantity = Math.min(MAX_QUANTITY, itemQuantity(item) + 1);
    persistItems();
    paintQuantity();
    renderSummary();
    updateActions();
  });

  const side = text("div", "item-side");
  const alternatives = Array.isArray(item.alternatives)
    ? item.alternatives
    : [];
  if (item.status === "found" && alternatives.length > 1) {
    const compare = button("compare-btn", `Compare ${alternatives.length}`);
    compare.title = `Compare ${alternatives.length} options from Safeway`;
    compare.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      openCompare(item);
    });
    side.append(compare);
  }

  side.append(controls);
  article.append(side);
  paintQuantity();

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

    state.items = preserveItemState(data.items);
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

function openConfirm(action, payload = {}) {
  if (state.busy) return;

  const checked = checkedCount();
  const total = state.items.length;
  if (action === "clearChecked" && checked === 0) return;
  if (action === "clearAll" && total === 0) return;
  if (action === "deleteRecipe" && !payload.recipe) return;

  state.confirmAction = { action, ...payload };

  if (action === "clearChecked") {
    els.modalMessage.textContent = `Remove ${checked} checked ${plural(
      checked,
      "item"
    )}?`;
    els.modalConfirm.textContent = "Remove";
  } else if (action === "clearAll") {
    els.modalMessage.textContent = `Remove all ${total} ${plural(
      total,
      "item"
    )}?`;
    els.modalConfirm.textContent = "Remove";
  } else {
    els.modalMessage.textContent = `Delete the recipe “${payload.recipe.name}”?`;
    els.modalConfirm.textContent = "Delete";
  }

  els.modalOverlay.hidden = false;
  els.modalCancel.focus();
}

function closeConfirm() {
  state.confirmAction = null;
  els.modalConfirm.textContent = "Remove";
  els.modalOverlay.hidden = true;
}

async function confirmAction() {
  const pending = state.confirmAction;
  if (!pending) return;

  if (pending.action === "deleteRecipe") {
    closeConfirm();
    await deleteRecipe(pending.recipe.recipe_id);
    return;
  }

  if (pending.action === "clearChecked") {
    state.items = state.items.filter((item) => !item.checked);
    if (state.items.length === 0) {
      state.summaryMeta = null;
      state.showInput = true;
      state.adding = false;
    }
  } else if (pending.action === "clearAll") {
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
      const fresh = await api("/api/lookup", {
        method: "POST",
        body: JSON.stringify({ text: itemsText() }),
      });
      state.items = preserveItemState(fresh.items);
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

function switchTab(tab, options = {}) {
  const target = tab === "recipes" ? "recipes" : "shopping";
  const showRecipes = target === "recipes";
  state.activeTab = target;

  els.tabShopping.classList.toggle("is-active", !showRecipes);
  els.tabRecipes.classList.toggle("is-active", showRecipes);
  els.tabShopping.setAttribute("aria-selected", String(!showRecipes));
  els.tabRecipes.setAttribute("aria-selected", String(showRecipes));
  els.tabShopping.tabIndex = showRecipes ? -1 : 0;
  els.tabRecipes.tabIndex = showRecipes ? 0 : -1;
  els.shoppingPanel.hidden = showRecipes;
  els.recipesPanel.hidden = !showRecipes;

  if (options.persist !== false) {
    try {
      localStorage.setItem(TAB_KEY, target);
    } catch {
      // Ignore storage failures.
    }
  }

  if (showRecipes) loadRecipes();
}

async function loadRecipes(force = false) {
  if (state.recipesLoaded && !force) {
    renderRecipes();
    return;
  }

  try {
    const data = await api("/api/recipes");
    state.recipes = Array.isArray(data.recipes) ? data.recipes : [];
    state.recipesLoaded = true;
    renderRecipes();
  } catch (error) {
    renderRecipes();
    showRecipesStatus("error", error.message);
  }
}

function renderRecipes() {
  els.recipeList.replaceChildren();
  els.recipesEmpty.hidden =
    state.recipes.length > 0 || !els.recipeForm.hidden;

  for (const recipe of state.recipes) {
    els.recipeList.append(renderRecipeCard(recipe));
  }
}

function renderRecipeCard(recipe) {
  const card = text("article", "recipe-card");

  const main = text("div", "recipe-card-main");
  const heading = text("div", "recipe-card-heading");
  heading.append(text("h3", "", recipe.name));
  heading.append(
    chip(
      `${recipe.ingredient_count} ${plural(
        recipe.ingredient_count,
        "ingredient"
      )}`
    )
  );
  const updated = recipe.updated_at || recipe.created_at;
  if (updated) {
    heading.append(
      text("span", "recipe-updated", `Updated ${formatDate(updated)}`)
    );
  }
  main.append(heading);

  const ingredients = Array.isArray(recipe.parsed_ingredients)
    ? recipe.parsed_ingredients
    : [];
  if (ingredients.length) {
    const preview = text("div", "recipe-ingredient-chips");
    for (const ingredient of ingredients.slice(0, 12)) {
      preview.append(chip(ingredient));
    }
    if (ingredients.length > 12) {
      preview.append(chip(`+${ingredients.length - 12} more`));
    }
    main.append(preview);
  }

  const actions = text("div", "recipe-actions");
  const use = button("btn btn-primary btn-small", "Add to list");
  use.addEventListener("click", () => useRecipe(recipe));
  const edit = button("btn btn-secondary btn-small", "Edit");
  edit.addEventListener("click", () => openRecipeForm(recipe));
  const remove = button("btn btn-danger btn-small", "Delete");
  remove.addEventListener("click", () => openConfirm("deleteRecipe", { recipe }));
  actions.append(use, edit, remove);

  card.append(main, actions);
  return card;
}

function openRecipeForm(recipe = null) {
  if (state.recipeBusy) return;

  state.recipeEditingId = recipe ? recipe.recipe_id : null;
  els.recipeId.value = recipe ? recipe.recipe_id : "";
  els.recipeName.value = recipe ? recipe.name : "";
  els.recipeIngredients.value = recipe ? recipe.ingredients : "";
  els.recipeFormTitle.textContent = recipe ? "Edit recipe" : "New recipe";
  els.recipeSaveBtn.textContent = recipe ? "Save changes" : "Save recipe";
  els.recipeForm.hidden = false;
  hideRecipesStatus();
  updateRecipeFormHint();
  renderRecipes();
  els.recipeName.focus();
  els.recipeForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function closeRecipeForm() {
  state.recipeEditingId = null;
  els.recipeForm.hidden = true;
  els.recipeForm.reset();
  els.recipeId.value = "";
  els.recipeFormTitle.textContent = "New recipe";
  els.recipeSaveBtn.textContent = "Save recipe";
  updateRecipeFormHint();
  renderRecipes();
}

function updateRecipeFormHint() {
  const count = parseText(els.recipeIngredients.value).length;
  els.recipeFormHint.textContent = count
    ? `${count} ${plural(count, "ingredient")} detected.`
    : "One ingredient per line or comma separated.";
}

function setRecipeBusy(value) {
  state.recipeBusy = value;
  els.recipeName.disabled = value;
  els.recipeIngredients.disabled = value;
  els.recipeSaveBtn.disabled = value;
  els.recipeCancelBtn.disabled = value;
  els.recipeSaveBtn.textContent = value
    ? "Saving…"
    : state.recipeEditingId
      ? "Save changes"
      : "Save recipe";
}

async function saveRecipe(event) {
  event.preventDefault();
  if (state.recipeBusy) return;

  const name = els.recipeName.value.trim();
  const ingredients = els.recipeIngredients.value.trim();

  if (!name) {
    showRecipesStatus("error", "Give the recipe a name.");
    els.recipeName.focus();
    return;
  }
  if (parseText(ingredients).length === 0) {
    showRecipesStatus("error", "Add at least one ingredient.");
    els.recipeIngredients.focus();
    return;
  }

  const editing = state.recipeEditingId;
  setRecipeBusy(true);

  try {
    await api(
      editing ? `/api/recipes/${encodeURIComponent(editing)}` : "/api/recipes",
      {
        method: editing ? "PUT" : "POST",
        body: JSON.stringify({ name, ingredients }),
      }
    );
    await loadRecipes(true);
    closeRecipeForm();
    showRecipesStatus(
      "success",
      editing ? `“${name}” updated.` : `“${name}” saved.`
    );
  } catch (error) {
    showRecipesStatus("error", error.message);
  } finally {
    setRecipeBusy(false);
  }
}

async function deleteRecipe(recipeId) {
  try {
    await api(`/api/recipes/${encodeURIComponent(recipeId)}`, {
      method: "DELETE",
    });
    state.recipes = state.recipes.filter(
      (recipe) => recipe.recipe_id !== recipeId
    );
    if (state.recipeEditingId === recipeId) closeRecipeForm();
    renderRecipes();
    showRecipesStatus("success", "Recipe deleted.");
  } catch (error) {
    showRecipesStatus("error", error.message);
  }
}

function useRecipe(recipe) {
  if (state.busy) return;

  switchTab("shopping");
  els.text.value = recipe.ingredients;
  persistDraft();
  state.adding = state.items.length > 0;
  state.showInput = true;
  updateInputVisibility();
  updateSortLabel();
  updateHint();
  els.inputCard.scrollIntoView({ behavior: "smooth", block: "start" });
  handleSubmit();
}

function saveCurrentAsRecipe() {
  if (!state.items.length || state.busy) return;

  switchTab("recipes");
  openRecipeForm();
  els.recipeIngredients.value = itemsText();
  updateRecipeFormHint();
  els.recipeName.focus();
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
  els.saveRecipeBtn.addEventListener("click", saveCurrentAsRecipe);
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
  els.compareClose.addEventListener("click", closeCompare);
  els.compareOverlay.addEventListener("click", (event) => {
    if (event.target === els.compareOverlay) closeCompare();
  });
  els.imageOverlay.addEventListener("click", closeImagePreview);
  els.imagePreview.addEventListener("click", closeImagePreview);
  els.imagePreview.addEventListener("error", closeImagePreview);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!els.imageOverlay.hidden) {
      closeImagePreview();
      return;
    }
    if (!els.compareOverlay.hidden) {
      closeCompare();
      return;
    }
    if (!els.modalOverlay.hidden) closeConfirm();
  });

  els.tabShopping.addEventListener("click", () => switchTab("shopping"));
  els.tabRecipes.addEventListener("click", () => switchTab("recipes"));
  els.tabShopping.addEventListener("keydown", (event) => {
    if (event.key === "ArrowRight" || event.key === "End") {
      event.preventDefault();
      switchTab("recipes");
      els.tabRecipes.focus();
    }
  });
  els.tabRecipes.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" || event.key === "Home") {
      event.preventDefault();
      switchTab("shopping");
      els.tabShopping.focus();
    }
  });

  els.newRecipeBtn.addEventListener("click", () => openRecipeForm());
  els.recipeForm.addEventListener("submit", saveRecipe);
  els.recipeCancelBtn.addEventListener("click", closeRecipeForm);
  els.recipeIngredients.addEventListener("input", updateRecipeFormHint);

  setBusy(false);
  updateInputVisibility();
  updateSortLabel();
  updateHint();
  updateCounter();
  updateActions();
  renderResults();
  loadStore();
  loadStats();

  let savedTab = "shopping";
  try {
    savedTab = localStorage.getItem(TAB_KEY) || "shopping";
  } catch {
    savedTab = "shopping";
  }
  switchTab(savedTab, { persist: false });
}

init();
