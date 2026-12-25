/* ==================================================
   CampusFind — Lost & Found Listing Pages Script
   Shared by lost-items.html and found-items.html
   Fetches real saved items from Flask + SQLite via
   /api/items for live searching and filtering.
   ================================================== */

// 1. Fallback Category Icons (shown when an item has no uploaded photo)
const categoryIcons = {
  "ID Card": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"></rect><line x1="7" y1="10" x2="11" y2="10"></line><line x1="7" y1="14" x2="15" y2="14"></line></svg>`,
  Electronics: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>`,
  Books: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path></svg>`,
  Keys: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"></circle><path d="m21 2-9.6 9.6"></path><path d="m15.5 7.5 3 3"></path></svg>`,
  Others: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path><polyline points="3.27 6.96 12 12.01 20.73 6.96"></polyline><line x1="12" y1="22.08" x2="12" y2="12"></line></svg>`,
  pin: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"></path><circle cx="12" cy="10" r="3"></circle></svg>`,
  calendar: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>`,
};

// 2. Determine which page we are on ("lost" or "found")
const pageStatus = document.body.dataset.pageStatus === "found" ? "found" : "lost";

// 3. Get DOM Elements
const filterForm = document.getElementById("filterForm");
const itemsGrid = document.getElementById("itemsGrid");
const emptyState = document.getElementById("emptyState");
const emptyTitle = document.getElementById("emptyTitle");
const emptyDesc = document.getElementById("emptyDesc");
const resultsCount = document.getElementById("resultsCount");

const searchInput = document.getElementById("searchInput");
const categoryFilter = document.getElementById("categoryFilter");
const locationFilter = document.getElementById("locationFilter");
const clearFiltersBtn = document.getElementById("clearFiltersBtn");
const emptyResetBtn = document.getElementById("emptyResetBtn");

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
const initialItemsEl = document.getElementById("initialItemsData");
const initialTotalEl = document.getElementById("initialTotalCount");
let currentItems = initialItemsEl ? JSON.parse(initialItemsEl.textContent) : [];
let totalForStatus = initialTotalEl ? JSON.parse(initialTotalEl.textContent) : 0;

let activeModalItem = null;
let searchTimer = null;
let toastTimer = null;

// 4. Create an Item Card Element Safely (no innerHTML with user data)
function createItemCard(item) {
  const isLost = item.status === "lost";
  const isReturned = item.report_status === "Returned";

  const card = document.createElement("article");
  card.className = "item-card listing-card";

  // Top Media Area (uploaded image if available, otherwise category icon)
  const media = document.createElement("div");
  media.className = "card-media";

  if (item.image_url) {
    const img = document.createElement("img");
    img.src = item.image_url;
    img.alt = item.name;
    media.appendChild(img);
  } else {
    const placeholder = document.createElement("div");
    placeholder.className = "media-placeholder-icon";
    placeholder.setAttribute("aria-hidden", "true");
    placeholder.innerHTML = categoryIcons[item.category] || categoryIcons.Others;
    media.appendChild(placeholder);
  }

  const badge = document.createElement("span");
  if (isReturned) {
    badge.className = "status-pill status-returned";
    badge.textContent = "Returned";
  } else {
    badge.className = `status-pill ${isLost ? "status-lost" : "status-found"}`;
    badge.textContent = isLost ? "Lost" : "Found";
  }
  media.appendChild(badge);

  // Card Content
  const body = document.createElement("div");
  body.className = "card-body";

  const titleWrap = document.createElement("div");
  const cat = document.createElement("p");
  cat.className = "item-category";
  cat.textContent = item.category;
  const title = document.createElement("h2");
  title.className = "item-title";
  title.textContent = item.name;
  titleWrap.append(cat, title);

  const desc = document.createElement("p");
  desc.className = "item-desc";
  desc.textContent = item.description;

  const meta = document.createElement("div");
  meta.className = "item-meta";

  const locRow = document.createElement("span");
  locRow.className = "meta-row";
  locRow.innerHTML = categoryIcons.pin;
  locRow.appendChild(document.createTextNode(` ${item.location}`));

  const dateRow = document.createElement("span");
  dateRow.className = "meta-row";
  dateRow.innerHTML = categoryIcons.calendar;
  dateRow.appendChild(document.createTextNode(` ${item.date}`));

  meta.append(locRow, dateRow);

  // Card Actions
  const actionsWrap = document.createElement("div");
  actionsWrap.className = "card-actions";

  const detailsBtn = document.createElement("button");
  detailsBtn.type = "button";
  detailsBtn.className = "btn btn-secondary item-card-btn";
  detailsBtn.textContent = "View Details";
  detailsBtn.dataset.itemId = String(item.id);
  actionsWrap.appendChild(detailsBtn);

  // Add "Claim Item" button on found-item listings
  if (!isLost) {
    if (isReturned) {
      const doneTag = document.createElement("span");
      doneTag.className = "card-status-note";
      doneTag.textContent = "Item returned to owner";
      actionsWrap.appendChild(doneTag);
    } else if (item.is_owner) {
      const ownTag = document.createElement("span");
      ownTag.className = "card-status-note";
      ownTag.textContent = "Reported by you";
      actionsWrap.appendChild(ownTag);
    } else {
      const claimLink = document.createElement("a");
      claimLink.href = item.claim_url;
      claimLink.className = "btn btn-primary item-card-btn";
      claimLink.textContent = "Claim Item";
      actionsWrap.appendChild(claimLink);
    }
  }

  body.append(titleWrap, desc, meta, actionsWrap);
  card.append(media, body);
  return card;
}

// 5. Render Items & Empty State
function renderItems(items, total) {
  currentItems = items;
  totalForStatus = total;
  itemsGrid.innerHTML = "";

  const statusWord = pageStatus === "lost" ? "lost" : "found";
  const itemLabel = total === 1 ? "item" : "items";
  resultsCount.textContent = `Showing ${items.length} of ${total} ${statusWord} ${itemLabel}`;

  if (items.length === 0) {
    const hasFilter =
      searchInput.value.trim() !== "" ||
      categoryFilter.value !== "all" ||
      locationFilter.value !== "all";

    emptyTitle.textContent = hasFilter
      ? "No matching items found"
      : `No ${statusWord} items reported yet`;
    emptyDesc.textContent = hasFilter
      ? "Try searching a different item name or resetting your filters."
      : `Once students submit a ${statusWord} item report, it will appear here.`;
    emptyResetBtn.classList.toggle("hidden", !hasFilter);
    emptyState.classList.remove("hidden");
    return;
  }

  emptyState.classList.add("hidden");
  items.forEach((item) => {
    itemsGrid.appendChild(createItemCard(item));
  });
}

// 6. Query Flask API to Search & Filter Saved SQLite Records
async function fetchFilteredItems() {
  const params = new URLSearchParams();
  params.set("status", pageStatus);

  const query = searchInput.value.trim();
  const category = categoryFilter.value;
  const location = locationFilter.value;

  if (query) params.set("q", query);
  if (category !== "all") params.set("category", category);
  if (location !== "all") params.set("location", location);

  try {
    const response = await fetch(`/api/items?${params.toString()}`);
    if (!response.ok) return;
    const data = await response.json();
    renderItems(data.items, data.total);
  } catch (error) {
    showToast("Could not load items from the server. Please make sure Flask is running.");
  }
}

function resetFilters() {
  searchInput.value = "";
  categoryFilter.value = "all";
  locationFilter.value = "all";
  fetchFilteredItems();
}

// 7. Item Details Modal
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
  activeModalItem = null;
}

// 8. Toast Notification Helper
function showToast(message) {
  toastMessage.textContent = message;
  toast.classList.remove("hidden");

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.add("hidden");
  }, 3200);
}

// 9. Event Listeners
if (filterForm) {
  filterForm.addEventListener("submit", (event) => {
    event.preventDefault();
    fetchFilteredItems();
  });
}

searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(fetchFilteredItems, 180);
});

categoryFilter.addEventListener("change", fetchFilteredItems);
locationFilter.addEventListener("change", fetchFilteredItems);
clearFiltersBtn.addEventListener("click", resetFilters);
emptyResetBtn.addEventListener("click", resetFilters);

itemsGrid.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-item-id]");
  if (!btn) return;
  const item = currentItems.find((entry) => entry.id === Number(btn.dataset.itemId));
  if (item) openModal(item);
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
  if (!activeModalItem) return;

  if (activeModalItem.status === "found" && activeModalItem.can_claim) {
    window.location.href = activeModalItem.claim_url;
    return;
  }

  closeModal();
  showToast("If you found this item, please report it via Report Found Item.");
});

// Mobile menu toggle
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });
}

// 10. Initial Render (uses the database items passed directly by Flask)
renderItems(currentItems, totalForStatus);
