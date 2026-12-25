/* ==================================================
   CampusFind — Homepage Interactivity
   Loads real saved items from Flask + SQLite via
   initial page JSON and /api/items.
   ================================================== */

// 1. Simple Inline SVG Icons (used when an item has no uploaded image)
const icons = {
  "ID Card": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"></rect><line x1="7" y1="10" x2="11" y2="10"></line><line x1="7" y1="14" x2="15" y2="14"></line></svg>`,
  Electronics: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`,
  Books: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path></svg>`,
  Keys: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"></circle><path d="m21 2-9.6 9.6"></path><path d="m15.5 7.5 3 3"></path></svg>`,
  Others: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path><polyline points="3.27 6.96 12 12.01 20.73 6.96"></polyline><line x1="12" y1="22.08" x2="12" y2="12"></line></svg>`,
  pin: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>`,
  calendar: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>`,
};

// 2. Get DOM Elements
const itemsGrid = document.getElementById("itemsGrid");
const emptyState = document.getElementById("emptyState");
const emptyTitle = document.getElementById("emptyTitle");
const emptyDesc = document.getElementById("emptyDesc");
const searchInput = document.getElementById("searchInput");
const filterButtons = document.querySelectorAll(".filter-btn");
const resetFiltersBtn = document.getElementById("resetFiltersBtn");

const statTotal = document.getElementById("statTotal");
const statLost = document.getElementById("statLost");
const statFound = document.getElementById("statFound");

const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");

const itemModal = document.getElementById("itemModal");
const modalStatus = document.getElementById("modalStatus");
const modalImageWrap = document.getElementById("modalImageWrap");
const modalImage = document.getElementById("modalImage");
const modalTitle = document.getElementById("modalTitle");
const modalDesc = document.getElementById("modalDesc");
const modalCategory = document.getElementById("modalCategory");
const modalLocation = document.getElementById("modalLocation");
const modalDate = document.getElementById("modalDate");
const modalStatusText = document.getElementById("modalStatusText");
const modalCloseBtn = document.getElementById("modalCloseBtn");
const modalDoneBtn = document.getElementById("modalDoneBtn");
const modalActionBtn = document.getElementById("modalActionBtn");

const toast = document.getElementById("toast");
const toastMessage = document.getElementById("toastMessage");

// Load initial items passed safely from Flask
const initialDataEl = document.getElementById("initialItemsData");
let currentItems = initialDataEl ? JSON.parse(initialDataEl.textContent) : [];
let activeModalItem = null;
let activeFilter = "all";
let searchTimer = null;
let toastTimer = null;

// 3. Build a Safe Item Card Element (using textContent to prevent XSS)
function createItemCard(item) {
  const isLost = item.status === "lost";

  const card = document.createElement("article");
  card.className = "item-card";

  // Top row: optional thumbnail or category icon + status badge
  const topRow = document.createElement("div");
  topRow.className = "item-card-top";

  const iconBox = document.createElement("div");
  iconBox.className = "item-icon";
  if (item.image_url) {
    const thumb = document.createElement("img");
    thumb.src = item.image_url;
    thumb.alt = item.name;
    thumb.className = "item-thumb";
    iconBox.classList.add("has-image");
    iconBox.appendChild(thumb);
  } else {
    iconBox.setAttribute("aria-hidden", "true");
    iconBox.innerHTML = icons[item.category] || icons.Others;
  }

  const pill = document.createElement("span");
  if (item.report_status === "Returned") {
    pill.className = "status-pill status-returned";
    pill.textContent = "Returned";
  } else {
    pill.className = `status-pill ${isLost ? "status-lost" : "status-found"}`;
    pill.textContent = isLost ? "Lost" : "Found";
  }

  topRow.append(iconBox, pill);

  // Title & category
  const headingWrap = document.createElement("div");
  const cat = document.createElement("p");
  cat.className = "item-category";
  cat.textContent = item.category;
  const title = document.createElement("h3");
  title.className = "item-title";
  title.textContent = item.name;
  headingWrap.append(cat, title);

  // Description
  const desc = document.createElement("p");
  desc.className = "item-desc";
  desc.textContent = item.description;

  // Metadata rows
  const meta = document.createElement("div");
  meta.className = "item-meta";

  const locRow = document.createElement("span");
  locRow.className = "meta-row";
  locRow.innerHTML = icons.pin;
  locRow.appendChild(document.createTextNode(` ${item.location}`));

  const dateRow = document.createElement("span");
  dateRow.className = "meta-row";
  dateRow.innerHTML = icons.calendar;
  dateRow.appendChild(document.createTextNode(` ${item.date}`));

  meta.append(locRow, dateRow);

  // Details button
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn btn-secondary item-card-btn";
  btn.textContent = "View Details";
  btn.dataset.itemId = String(item.id);

  card.append(topRow, headingWrap, desc, meta, btn);
  return card;
}

// 4. Render Cards and Empty State
function renderItems(items) {
  currentItems = items;
  itemsGrid.innerHTML = "";

  if (items.length === 0) {
    const hasFilter = activeFilter !== "all" || searchInput.value.trim() !== "";
    emptyTitle.textContent = hasFilter
      ? "No matching items found"
      : "No items reported yet";
    emptyDesc.textContent = hasFilter
      ? "Try switching the filter or clearing your search."
      : "Submit a lost or found item report to see it appear here.";
    resetFiltersBtn.classList.toggle("hidden", !hasFilter);
    emptyState.classList.remove("hidden");
    return;
  }

  emptyState.classList.add("hidden");
  items.forEach((item) => {
    itemsGrid.appendChild(createItemCard(item));
  });
}

// 5. Fetch Filtered Items from Flask + SQLite API
async function fetchItems() {
  const params = new URLSearchParams();
  params.set("status", activeFilter);
  params.set("limit", "6");

  const query = searchInput.value.trim();
  if (query) params.set("q", query);

  try {
    const response = await fetch(`/api/items?${params.toString()}`);
    if (!response.ok) return;
    const data = await response.json();

    statTotal.textContent = data.counts.total;
    statLost.textContent = data.counts.lost;
    statFound.textContent = data.counts.found;

    renderItems(data.items);
  } catch (error) {
    showToast("Could not load items from the server. Please make sure Flask is running.");
  }
}

// 6. Change Filter Helper
function setFilter(filterValue) {
  activeFilter = filterValue;

  filterButtons.forEach((btn) => {
    const isActive = btn.dataset.filter === filterValue;
    btn.classList.toggle("active", isActive);
    btn.setAttribute("aria-selected", String(isActive));
  });

  fetchItems();
}

// 7. Show Temporary Toast Message
function showToast(message) {
  toastMessage.textContent = message;
  toast.classList.remove("hidden");

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.add("hidden");
  }, 3200);
}

// 8. Open & Close Item Details Modal
function openModal(item) {
  activeModalItem = item;
  const isLost = item.status === "lost";
  const isReturned = item.report_status === "Returned";

  if (isReturned) {
    modalStatus.textContent = "Returned";
    modalStatus.className = "status-pill status-returned";
  } else {
    modalStatus.textContent = isLost ? "Lost" : "Found";
    modalStatus.className = `status-pill ${isLost ? "status-lost" : "status-found"}`;
  }
  modalTitle.textContent = item.name;
  modalDesc.textContent = item.description;
  modalCategory.textContent = item.category;
  modalLocation.textContent = item.location;
  modalDate.textContent = item.date;
  modalStatusText.textContent = isReturned ? "Returned" : item.report_status || (isLost ? "Lost" : "Found");

  if (!isLost && item.can_claim) {
    modalActionBtn.textContent = "Claim Item";
    modalActionBtn.classList.remove("hidden");
  } else if (isLost) {
    modalActionBtn.textContent = "I Found This Item";
    modalActionBtn.classList.remove("hidden");
  } else {
    modalActionBtn.classList.add("hidden");
  }

  if (item.image_url) {
    modalImage.src = item.image_url;
    modalImage.alt = item.name;
    modalImageWrap.classList.remove("hidden");
  } else {
    modalImage.src = "";
    modalImage.alt = "";
    modalImageWrap.classList.add("hidden");
  }

  itemModal.classList.remove("hidden");
}

function closeModal() {
  itemModal.classList.add("hidden");
}

// 9. Event Listeners
filterButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    setFilter(btn.dataset.filter);
  });
});

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(fetchItems, 180);
});

resetFiltersBtn.addEventListener("click", () => {
  searchInput.value = "";
  setFilter("all");
});

itemsGrid.addEventListener("click", (event) => {
  const detailsBtn = event.target.closest("[data-item-id]");
  if (!detailsBtn) return;

  const itemId = Number(detailsBtn.dataset.itemId);
  const selectedItem = currentItems.find((item) => item.id === itemId);
  if (selectedItem) openModal(selectedItem);
});

modalCloseBtn.addEventListener("click", closeModal);
modalDoneBtn.addEventListener("click", closeModal);
itemModal.addEventListener("click", (event) => {
  if (event.target === itemModal) closeModal();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !itemModal.classList.contains("hidden")) {
    closeModal();
  }
});

modalActionBtn.addEventListener("click", () => {
  if (activeModalItem && activeModalItem.status === "found" && activeModalItem.can_claim) {
    window.location.href = activeModalItem.claim_url;
    return;
  }
  closeModal();
  showToast("If you found this item, please submit it via Report Found Item.");
});

// Mobile navigation menu toggle
menuToggle.addEventListener("click", () => {
  const isOpen = navLinks.classList.toggle("open");
  menuToggle.setAttribute("aria-expanded", String(isOpen));
});

// 10. Initial Page Render (uses the database items passed by Flask)
renderItems(currentItems);
