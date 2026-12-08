const els = {
  inputCard: document.getElementById("input-card"),
  text: document.getElementById("ingredients"),
  sortBtn: document.getElementById("sort-btn"),
  storeLine: document.getElementById("store-line"),
  retailerSelect: document.getElementById("retailer-select"),
  counter: document.getElementById("counter"),
  status: document.getElementById("status"),
  resultFilters: document.getElementById("result-filters"),
  inStoreOnly: document.getElementById("in-store-only"),
  results: document.getElementById("results"),
  summary: document.getElementById("summary"),
  storeSummary: document.getElementById("store-summary"),
  groups: document.getElementById("groups"),
  parseHint: document.getElementById("parse-hint"),
  listActions: document.getElementById("list-actions"),
  compareStoresBtn: document.getElementById("compare-stores-btn"),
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
  compareAllStoresBtn: document.getElementById("compare-all-stores"),
  storeCompareOverlay: document.getElementById("store-compare-overlay"),
  storeCompareTitle: document.getElementById("store-compare-title"),
  storeCompareSubtitle: document.getElementById("store-compare-subtitle"),
  storeCompareSummary: document.getElementById("store-compare-summary"),
  storeCompareBody: document.getElementById("store-compare-body"),
  storeCompareClose: document.getElementById("store-compare-close"),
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
const RETAILER_KEY = "farm-to-table-retailer-v1";
const IN_STORE_KEY = "farm-to-table-in-store-only-v1";
const MAX_QUANTITY = 99;

const state = {
  items: [],
  showInput: true,
  adding: false,
  busy: false,
  confirmAction: null,
  activeTab: "shopping",
  recipes: [],
  recipesLoaded: false,
  recipeEditingId: null,
  recipeBusy: false,
  retailer: "safeway",
  retailers: [],
  inStoreOnly: false,
  compareItem: null,
  storeCompare: null,
  compareStoresBusy: false,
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

function retailerLabel(retailerId = state.retailer) {
  const found = state.retailers.find((retailer) => retailer.id === retailerId);
  return found ? found.name : retailerId === "costco" ? "Costco" : "Safeway";
}

function visibleItems() {
  if (state.retailer !== "costco" || !state.inStoreOnly) {
    return state.items;
  }
  return state.items.filter((item) => !item.online_only);
}

function storeKey(item) {
  if (!item || item.retailer !== "costco") return "safeway";
  return item.online_only ? "costco_online" : "costco_warehouse";
}

function storeLabelFor(key) {
  if (key === "costco_online") return "Costco online";
  if (key === "costco_warehouse") return "Costco warehouse";
  return "Safeway";
}

function storeRank(key) {
  if (key === "safeway") return 0;
  if (key === "costco_warehouse") return 1;
  return 2;
}

function optionStoreKey(option, item) {
  const retailer = option.retailer || (item && item.retailer) || state.retailer;
  if (retailer !== "costco") return "safeway";
  return option.online_only ? "costco_online" : "costco_warehouse";
}

function cheapestOption(options) {
  const list = (options || []).filter(Boolean);
  const available = list.filter((option) => option.in_stock !== false);
  const pool = available.length ? available : list;
  return pool.length ? [...pool].sort(compareSort)[0] : null;
}

function updateRetailerUI() {
  const isCostco = state.retailer === "costco";
  if (els.resultFilters) {
    els.resultFilters.hidden = !isCostco || state.items.length === 0;
  }
  if (els.inStoreOnly) {
    els.inStoreOnly.checked = state.inStoreOnly;
  }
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
    localStorage.setItem(ITEMS_KEY, JSON.stringify({ items: state.items }));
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

  try {
    const savedRetailer = localStorage.getItem(RETAILER_KEY);
    if (savedRetailer) state.retailer = savedRetailer;
    state.inStoreOnly = localStorage.getItem(IN_STORE_KEY) === "1";
  } catch {
    // Keep defaults when storage is unavailable.
  }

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
  const grouping = state.retailer === "costco" ? "department" : "aisle";
  els.sortBtn.textContent =
    state.adding && state.items.length > 0
      ? "Add to list"
      : `Sort by ${grouping}`;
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
  els.compareStoresBtn.disabled = value;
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
  els.compareStoresBtn.hidden = total === 0;
  els.saveRecipeBtn.hidden = total === 0;
  els.addMoreBtn.hidden = total === 0;
  els.clearCheckedBtn.hidden = total === 0 || checked === 0;
  els.clearCheckedBtn.textContent = `Clear checked (${checked})`;
  els.clearAllBtn.hidden = total === 0;

  for (const control of [
    els.compareStoresBtn,
    els.saveRecipeBtn,
    els.addMoreBtn,
    els.clearCheckedBtn,
    els.clearAllBtn,
  ]) {
    control.disabled = state.busy;
  }
}

function renderSummary() {
  if (state.items.length === 0) {
    els.summary.textContent = "";
    if (els.storeSummary) {
      els.storeSummary.hidden = true;
      els.storeSummary.textContent = "";
    }
    return;
  }

  const total = state.items.length;
  const found = state.items.filter((item) => item.status === "found").length;
  const notFound = state.items.filter(
    (item) => item.status === "not_found"
  ).length;
  const errors = state.items.filter((item) => item.status === "error").length;
  const checked = checkedCount();
  const totalPrice = estimatedTotal();

  const parts = [`${total} ${plural(total, "ingredient")}`, `${found} found`];
  if (notFound) parts.push(`${notFound} not found`);
  if (errors) parts.push(`${errors} failed`);
  if (checked) parts.push(`${checked} checked`);
  if (state.retailer === "costco" && state.inStoreOnly) {
    parts.push("in-store only");
  }
  if (totalPrice > 0) parts.push(`est. $${totalPrice.toFixed(2)}`);

  els.summary.textContent = parts.join(" · ");
  renderStoreSummary();
}

function renderStoreSummary() {
  if (!els.storeSummary) return;
  if (state.items.length === 0) {
    els.storeSummary.hidden = true;
    els.storeSummary.textContent = "";
    return;
  }

  const totals = new Map();
  for (const item of state.items) {
    if (item.status !== "found" || typeof item.price !== "number") continue;
    const key = storeKey(item);
    totals.set(key, (totals.get(key) || 0) + item.price * itemQuantity(item));
  }

  const keys = [...totals.keys()].sort(
    (left, right) => storeRank(left) - storeRank(right)
  );
  if (keys.length <= 1) {
    els.storeSummary.hidden = true;
    els.storeSummary.textContent = "";
    return;
  }

  const parts = keys.map(
    (key) => `${storeLabelFor(key)} $${totals.get(key).toFixed(2)}`
  );
  parts.push(`mixed $${estimatedTotal().toFixed(2)}`);
  els.storeSummary.hidden = false;
  els.storeSummary.textContent = parts.join(" · ");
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
  state.compareItem = item;
  const selectedPid = item.pid === null || item.pid === undefined
    ? null
    : String(item.pid);
  const retailers = new Set(
    alternatives.map((option) => optionStoreKey(option, item))
  );

  els.compareTitle.textContent = `Compare ${item.ingredient}`;
  els.compareSubtitle.textContent = `${alternatives.length} ${
    retailers.size > 1 ? "cross-store" : retailerLabel(item.retailer || state.retailer)
  } ${plural(
    alternatives.length,
    "result"
  )} · sorted by price per unit, lowest first · use “Use this” to swap the product`;
  els.compareBody.replaceChildren();

  const scroll = text("div", "compare-scroll");
  const table = document.createElement("table");
  table.className = "compare-table";

  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of [
    "Product",
    "Store",
    "Size",
    "Price",
    "Unit price",
    "Location",
    "Stock",
    "Choose",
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
    const productMain = text("div", "compare-product-main");
    const optionName = option.product_name || "Unnamed product";

    if (option.image_url) {
      const thumb = document.createElement("img");
      thumb.className = "compare-thumb";
      thumb.src = option.image_url;
      thumb.alt = optionName;
      thumb.loading = "lazy";
      thumb.referrerPolicy = "no-referrer";
      thumb.title = "Click to enlarge";
      thumb.addEventListener("error", () => thumb.remove());
      thumb.addEventListener("click", (event) => {
        event.stopPropagation();
        openImagePreview(option.image_url, optionName);
      });
      productMain.append(thumb);
    }

    const details = text("div", "compare-product-details");
    details.append(text("span", "compare-name", optionName));

    const badges = text("div", "compare-badges");
    if (selected) badges.append(chip("Selected", "good"));
    if (index === lowestIndex) badges.append(chip("Lowest unit price", "good"));
    if (option.online_only) {
      badges.append(chip("Online only", "warn"));
    } else if (option.warehouse_only) {
      badges.append(chip("Warehouse only", "good"));
    } else if (option.in_store) {
      badges.append(
        chip(option.channel === "both" ? "In warehouse + online" : "In warehouse", "good")
      );
    }
    if (option.exact_match === false) {
      badges.append(chip("Partial match", "warn"));
    }
    if (badges.childElementCount > 0) details.append(badges);
    productMain.append(details);
    productCell.append(productMain);
    row.append(productCell);

    row.append(
      text(
        "td",
        "compare-store",
        storeLabelFor(optionStoreKey(option, item))
      )
    );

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
    for (const value of [
      option.aisle,
      option.department,
      option.aisle_name,
    ]) {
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

    const chooseCell = document.createElement("td");
    chooseCell.className = "compare-choose";
    if (selected) {
      const current = button("btn compare-use", "Selected");
      current.disabled = true;
      chooseCell.append(current);
    } else {
      const useBtn = button("btn compare-use", "Use this");
      useBtn.setAttribute(
        "aria-label",
        `Use ${optionName} for ${item.ingredient}`
      );
      useBtn.addEventListener("click", () => selectAlternative(item, option));
      chooseCell.append(useBtn);
    }
    row.append(chooseCell);

    body.append(row);
  });

  table.append(head, body);
  scroll.append(table);
  els.compareBody.append(scroll);
  els.compareOverlay.hidden = false;
  els.compareClose.focus();
}

function applyOption(item, option) {
  // Swap the chosen product into the list item. The ingredient, checklist
  // state, quantity, fetch timestamp, and the full alternative list stay put.
  Object.assign(item, {
    status: "found",
    pid: option.pid,
    upc: option.upc,
    product_name: option.product_name,
    department: option.department,
    aisle: option.aisle,
    aisle_name: option.aisle_name,
    shelf_name: option.shelf_name,
    price: option.price,
    list_price: option.list_price,
    size: option.size,
    size_quantity: option.size_quantity,
    size_unit: option.size_unit,
    price_per_unit: option.price_per_unit,
    price_per_unit_label: option.price_per_unit_label,
    price_per_unit_display: option.price_per_unit_display,
    in_stock: option.in_stock,
    image_url: option.image_url,
    retailer: option.retailer || item.retailer || state.retailer,
    in_store: option.in_store,
    online_only: option.online_only,
    warehouse_only: option.warehouse_only,
    channel: option.channel,
    product_url: option.product_url,
    category: option.category,
    note: option.note,
    match_coverage: option.match_coverage,
    exact_match: option.exact_match,
  });

  persistItems();
  renderResults();
  updateCounter();
  updateActions();
  renderSummary();
}

function selectAlternative(item, option) {
  applyOption(item, option);
  closeCompare();
  showStatus(
    "success",
    `Now using ${option.product_name || "the selected product"} for ${
      item.ingredient
    }.`
  );
}

function closeCompare() {
  els.compareOverlay.hidden = true;
  els.compareBody.replaceChildren();
  state.compareItem = null;
}

function sameOption(left, right) {
  if (!left || !right) return false;
  const leftKey = left.pid || left.product_name;
  const rightKey = right.pid || right.product_name;
  return (
    String(left.retailer || "") === String(right.retailer || "") &&
    String(leftKey) === String(rightKey)
  );
}

function closeStoreCompare() {
  els.storeCompareOverlay.hidden = true;
  els.storeCompareBody.replaceChildren();
  els.storeCompareSummary.replaceChildren();
}

function applyStoreOption(compareItem, option) {
  const item = state.items.find(
    (entry) => ingredientKey(entry.ingredient) === ingredientKey(compareItem.ingredient)
  );
  if (!item) return null;
  applyOption(item, option);
  return item;
}

function useStoreOption(compareItem, option) {
  const item = applyStoreOption(compareItem, option);
  if (!item) return;
  showStatus(
    "success",
    `Now using ${option.product_name || "the selected product"} from ${storeLabelFor(
      optionStoreKey(option, item)
    )} for ${compareItem.ingredient}.`
  );
}

function useCheapestMix() {
  if (!state.storeCompare) return;
  let applied = 0;
  let skipped = 0;
  const stores = new Set();
  for (const compareItem of state.storeCompare.items) {
    const best = compareItem.best;
    if (!best || best.exact_match === false) {
      skipped += 1;
      continue;
    }
    const item = applyStoreOption(compareItem, best);
    if (!item) {
      skipped += 1;
      continue;
    }
    applied += 1;
    stores.add(storeLabelFor(optionStoreKey(best, item)));
  }
  closeStoreCompare();
  if (applied) {
    let message = `Applied the cheapest mix to ${applied} ${plural(
      applied,
      "ingredient"
    )} across ${stores.size} ${plural(stores.size, "store")}.`;
    if (skipped) {
      message += ` Skipped ${skipped} ${plural(
        skipped,
        "item"
      )} without an exact match.`;
    }
    showStatus("success", message);
  } else {
    showStatus(
      "warning",
      "No exact-match products were available for the cheapest mix."
    );
  }
}

async function shopStore(retailer) {
  closeStoreCompare();
  await changeRetailer(retailer, true);
}

function storeCompareCell(compareItem, option) {
  const cell = document.createElement("td");
  cell.className = "store-compare-cell";
  if (!option) {
    cell.append(text("span", "muted", "—"));
    return cell;
  }

  const best = sameOption(option, compareItem.best);
  if (best) cell.classList.add("is-best");

  const product = text("div", "store-compare-product");
  product.append(text("span", "store-compare-name", option.product_name || "Unnamed"));
  const priceParts = [];
  if (typeof option.price === "number") priceParts.push(`$${option.price.toFixed(2)}`);
  if (option.price_per_unit_display) priceParts.push(option.price_per_unit_display);
  product.append(text("span", "store-compare-price", priceParts.join(" · ")));

  const badges = text("div", "compare-badges");
  if (best) badges.append(chip("Best price", "good"));
  if (option.exact_match === false) badges.append(chip("Partial match", "warn"));
  if (option.online_only) badges.append(chip("Online only", "warn"));
  if (badges.childElementCount) product.append(badges);

  const useBtn = button("btn compare-use store-use", "Use");
  useBtn.addEventListener("click", () =>
    useStoreOption(compareItem, option)
  );
  product.append(useBtn);
  cell.append(product);
  return cell;
}

function renderStoreCompare(data) {
  const columns = ["safeway", "costco_warehouse", "costco_online"];
  const labels = {
    safeway: "Safeway",
    costco_warehouse: "Costco warehouse",
    costco_online: "Costco online",
  };
  const quantities = new Map(
    state.items.map((item) => [ingredientKey(item.ingredient), itemQuantity(item)])
  );

  const totals = { safeway: 0, costco_warehouse: 0, costco_online: 0 };
  let mixedTotal = 0;
  for (const item of data.items) {
    const quantity = quantities.get(ingredientKey(item.ingredient)) || 1;
    for (const column of columns) {
      const option = item.stores[column];
      if (option && typeof option.price === "number") {
        totals[column] += option.price * quantity;
      }
    }
    if (item.best && typeof item.best.price === "number") {
      mixedTotal += item.best.price * quantity;
    }
  }

  const retailerErrors = new Map(
    (data.retailers || []).map((retailer) => [retailer.id, retailer.error])
  );
  const retailerConfigured = new Map(
    (data.retailers || []).map((retailer) => [retailer.id, retailer.configured])
  );

  els.storeCompareTitle.textContent = "Compare stores";
  els.storeCompareSubtitle.textContent = `${data.items.length} ${plural(
    data.items.length,
    "ingredient"
  )} · live prices · quantities included`;
  els.storeCompareSummary.replaceChildren();

  for (const column of columns) {
    const card = text("div", "store-total");
    const errorKey = column === "safeway" ? "safeway" : "costco";
    const error =
      retailerErrors.get(errorKey) ||
      (retailerConfigured.get(errorKey) === false ? "Not configured" : null);
    card.append(text("span", "store-total-label", labels[column]));
    if (error) {
      card.classList.add("is-error");
      card.title = error;
      card.append(text("span", "store-total-value", "Unavailable"));
    } else {
      card.append(
        text("span", "store-total-value", `$${totals[column].toFixed(2)}`)
      );
      const shopBtn = button("btn btn-secondary store-shop", "Shop");
      shopBtn.addEventListener("click", () =>
        shopStore(column === "safeway" ? "safeway" : "costco")
      );
      card.append(shopBtn);
    }
    els.storeCompareSummary.append(card);
  }

  const bestCard = text("div", "store-total store-total-best");
  bestCard.append(text("span", "store-total-label", "Cheapest mix"));
  bestCard.append(text("span", "store-total-value", `$${mixedTotal.toFixed(2)}`));
  const mixBtn = button("btn btn-primary store-use-mix", "Use cheapest mix");
  mixBtn.addEventListener("click", useCheapestMix);
  bestCard.append(mixBtn);
  els.storeCompareSummary.append(bestCard);

  const scroll = text("div", "compare-scroll");
  const table = document.createElement("table");
  table.className = "compare-table store-compare-table";
  const head = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of [
    "Ingredient",
    labels.safeway,
    labels.costco_warehouse,
    labels.costco_online,
    "Best",
  ]) {
    headRow.append(text("th", "", label));
  }
  head.append(headRow);

  const body = document.createElement("tbody");
  for (const compareItem of data.items) {
    const row = document.createElement("tr");
    const ingredientCell = document.createElement("td");
    ingredientCell.className = "store-compare-ingredient";
    ingredientCell.append(
      text("span", "store-compare-ingredient-name", compareItem.ingredient)
    );
    const quantity = quantities.get(ingredientKey(compareItem.ingredient)) || 1;
    if (quantity > 1) {
      ingredientCell.append(
        text("span", "store-compare-quantity", `×${quantity}`)
      );
    }
    row.append(ingredientCell);
    for (const column of columns) {
      row.append(storeCompareCell(compareItem, compareItem.stores[column]));
    }
    row.append(storeCompareCell(compareItem, compareItem.best));
    body.append(row);
  }

  table.append(head, body);
  scroll.append(table);
  els.storeCompareBody.replaceChildren(scroll);
  els.storeCompareOverlay.hidden = false;
  els.storeCompareClose.focus();
}

async function openStoreCompare() {
  if (state.busy || state.compareStoresBusy || !state.items.length) return;
  state.compareStoresBusy = true;
  els.compareStoresBtn.disabled = true;
  showStatus("loading", "Comparing stores live. This can take a minute…");
  try {
    const data = await api("/api/compare", {
      method: "POST",
      body: JSON.stringify({ text: itemsText() }),
    });
    state.storeCompare = data;
    renderStoreCompare(data);
    const storeCount = data.retailers.filter(
      (retailer) => retailer.configured !== false
    ).length;
    showStatus(
      "success",
      `Compared ${data.items.length} ${plural(
        data.items.length,
        "ingredient"
      )} across ${storeCount} ${plural(storeCount, "store")}.`
    );
  } catch (error) {
    showStatus("error", error.message);
  } finally {
    state.compareStoresBusy = false;
    els.compareStoresBtn.disabled = false;
  }
}

async function compareAllStoresForItem(item) {
  if (!item || state.compareStoresBusy) return;
  state.compareStoresBusy = true;
  els.compareAllStoresBtn.disabled = true;
  els.compareSubtitle.textContent = "Loading live prices from all stores…";
  try {
    const data = await api("/api/compare", {
      method: "POST",
      body: JSON.stringify({ text: item.ingredient }),
    });
    const compareItem = data.items[0];
    if (!compareItem || !compareItem.options.length) {
      showStatus("warning", `No products found for ${item.ingredient}.`);
      return;
    }
    item.alternatives = compareItem.options;
    item.bestOption = compareItem.best;
    item.storeOptions = compareItem.stores;
    item.allStoreOptions = true;
    openCompare(item);
  } catch (error) {
    showStatus("error", error.message);
    openCompare(item);
  } finally {
    state.compareStoresBusy = false;
    els.compareAllStoresBtn.disabled = false;
  }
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
    if (item.online_only) {
      meta.append(chip("Online only", "warn"));
    } else if (item.warehouse_only) {
      meta.append(chip("Warehouse only", "good"));
    } else if (item.in_store) {
      meta.append(
        chip(item.channel === "both" ? "In warehouse + online" : "In warehouse", "good")
      );
    }
    if (item.in_stock === true) meta.append(chip("In stock", "good"));
    if (item.in_stock === false) meta.append(chip("Out of stock", "bad"));
    if (item.department) meta.append(chip(item.department));
    if (item.aisle_name && item.aisle_name !== item.department) {
      meta.append(chip(item.aisle_name));
    }
    if (
      item.shelf_name &&
      item.shelf_name !== item.aisle_name &&
      item.shelf_name !== item.department
    ) {
      meta.append(chip(item.shelf_name));
    }
    if (item.note) meta.append(chip(item.note, "warn"));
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
    const fetchedChip = chip(`Fetched ${formatDate(item.cached_at)}`);
    const fetchedAt = new Date(item.cached_at);
    if (!Number.isNaN(fetchedAt.getTime())) {
      fetchedChip.title = fetchedAt.toLocaleString();
    }
    meta.append(fetchedChip);
  }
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
    compare.title = `Compare ${alternatives.length} options from ${retailerLabel(
      item.retailer || state.retailer
    )}`;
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
  updateRetailerUI();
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

  const items = visibleItems();
  if (items.length === 0) {
    els.groups.append(
      text(
        "p",
        "empty-filter",
        "No in-store items match this list. Turn off “In-store only” to see online-only products."
      )
    );
    renderSummary();
    updateCounter();
    updateActions();
    return;
  }

  const storeKeys = [...new Set(items.map(storeKey))].sort(
    (left, right) => storeRank(left) - storeRank(right)
  );

  if (storeKeys.length > 1) {
    for (const key of storeKeys) {
      const storeItems = items.filter((item) => storeKey(item) === key);
      const storeSection = text("section", "store-group");
      const storeHeader = text("div", "store-header");
      storeHeader.append(text("h2", "store-title", storeLabelFor(key)));
      storeHeader.append(
        text(
          "span",
          "store-count",
          `${storeItems.length} ${plural(storeItems.length, "item")}`
        )
      );
      storeSection.append(storeHeader);
      renderLocationGroups(storeItems, storeSection);
      els.groups.append(storeSection);
    }
  } else {
    renderLocationGroups(items, els.groups);
  }

  renderSummary();
  updateCounter();
  updateActions();
}

function renderLocationGroups(items, container) {
  const groups = new Map();
  for (const item of items) {
    const location = item.aisle || item.department || "Unknown";
    if (!groups.has(location)) groups.set(location, []);
    groups.get(location).push(item);
  }

  for (const [location, locationItems] of groups) {
    const section = text("section", "aisle-group");
    const header = text("div", "aisle-header");
    header.append(text("h2", "aisle-title", location));
    header.append(
      text(
        "span",
        "aisle-count",
        `${locationItems.length} ${plural(locationItems.length, "item")}`
      )
    );

    const departments = [
      ...new Set(
        locationItems
          .map((item) => item.department)
          .filter((department) => department && department !== location)
      ),
    ];
    if (departments.length) {
      header.append(text("p", "aisle-sub", departments.join(" · ")));
    }
    section.append(header);

    const list = text("div", "item-list");
    for (const item of locationItems) list.append(renderItem(item));
    section.append(list);
    container.append(section);
  }
}

function removeItem(item) {
  const index = state.items.indexOf(item);
  if (index === -1) return;

  state.items.splice(index, 1);

  if (state.items.length === 0) {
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
    const data = await api(
      `/api/store?retailer=${encodeURIComponent(state.retailer)}`
    );
    els.storeLine.textContent = data.store.label;
    els.storeLine.title = data.store.note || data.store.url;
  } catch (error) {
    els.storeLine.textContent = "Store unavailable — check .env";
    els.storeLine.title = error.message;
  }
}

function paintRetailerSelect() {
  if (!els.retailerSelect) return;
  els.retailerSelect.replaceChildren();
  const configured = state.retailers.filter((retailer) => retailer.configured);
  const list = configured.length ? configured : state.retailers;
  for (const retailer of list) {
    const option = document.createElement("option");
    option.value = retailer.id;
    option.textContent = retailer.configured
      ? retailer.name
      : `${retailer.name} (not configured)`;
    option.disabled = !retailer.configured;
    els.retailerSelect.append(option);
  }
  if (!list.some((retailer) => retailer.id === state.retailer)) {
    state.retailer = list[0] ? list[0].id : "safeway";
  }
  els.retailerSelect.value = state.retailer;
  updateRetailerUI();
}

async function loadRetailers() {
  try {
    const data = await api("/api/retailers");
    state.retailers = Array.isArray(data.retailers) ? data.retailers : [];
    paintRetailerSelect();
  } catch (error) {
    state.retailers = [
      { id: "safeway", name: "Safeway", configured: true },
    ];
    paintRetailerSelect();
    showStatus("warning", `Could not load retailers: ${error.message}`);
  }
}

async function changeRetailer(retailerId, force = false) {
  if (state.busy || (retailerId === state.retailer && !force)) return;
  state.retailer = retailerId;
  state.inStoreOnly = false;
  try {
    localStorage.setItem(RETAILER_KEY, state.retailer);
    localStorage.setItem(IN_STORE_KEY, "0");
  } catch {
    // Ignore storage failures.
  }
  updateRetailerUI();
  updateSortLabel();
  await loadStore();
  if (state.items.length > 0) {
    els.text.value = itemsText();
    state.adding = false;
    await handleSubmit();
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
        )} at ${retailerLabel()}…`
  );

  try {
    const data = await api("/api/lookup", {
      method: "POST",
      body: JSON.stringify({ text: combined, retailer: state.retailer }),
    });

    state.items = preserveItemState(data.items);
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
    const grouping = state.retailer === "costco" ? "department" : "aisle";
    let message = appending
      ? `Added ${parsed.length} ${plural(
          parsed.length,
          "ingredient"
        )}. ${summary.total} total, sorted by ${grouping}.`
      : `Sorted ${summary.total} ${plural(
          summary.total,
          "ingredient"
        )} by ${grouping}.`;
    message += ` Fetched live from ${retailerLabel()}.`;
    if (summary.errors > 0) {
      message += ` ${summary.errors} ${plural(
        summary.errors,
        "lookup"
      )} failed; try again.`;
    }
    showStatus(kind, message);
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
      state.showInput = true;
      state.adding = false;
    }
  } else if (pending.action === "clearAll") {
    state.items = [];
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
  els.compareStoresBtn.addEventListener("click", openStoreCompare);
  els.storeCompareClose.addEventListener("click", closeStoreCompare);
  els.storeCompareOverlay.addEventListener("click", (event) => {
    if (event.target === els.storeCompareOverlay) closeStoreCompare();
  });
  els.compareAllStoresBtn.addEventListener("click", () => {
    if (state.compareItem) compareAllStoresForItem(state.compareItem);
  });
  if (els.retailerSelect) {
    els.retailerSelect.addEventListener("change", (event) =>
      changeRetailer(event.target.value)
    );
  }
  if (els.inStoreOnly) {
    els.inStoreOnly.addEventListener("change", (event) => {
      state.inStoreOnly = event.target.checked;
      try {
        localStorage.setItem(IN_STORE_KEY, state.inStoreOnly ? "1" : "0");
      } catch {
        // Ignore storage failures.
      }
      renderResults();
    });
  }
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
    if (!els.storeCompareOverlay.hidden) {
      closeStoreCompare();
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
  loadRetailers().then(() => {
    updateSortLabel();
    updateRetailerUI();
    loadStore();
  });

  let savedTab = "shopping";
  try {
    savedTab = localStorage.getItem(TAB_KEY) || "shopping";
  } catch {
    savedTab = "shopping";
  }
  switchTab(savedTab, { persist: false });
}

init();
