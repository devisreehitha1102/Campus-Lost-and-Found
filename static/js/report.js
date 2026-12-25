/* ==================================================
   CampusFind — Report Form Validation & Interactivity
   Shared by report-lost.html and report-found.html
   Client-side checks run first, then valid forms are
   submitted to Python Flask (/report-lost or /report-found)
   and saved in SQLite.
   ================================================== */

// 1. Get DOM Elements
const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");

const reportForm = document.getElementById("reportForm");
const toast = document.getElementById("toast");
const toastMessage = document.getElementById("toastMessage");

let toastTimer = null;

// Show temporary toast message helper
function showToast(message) {
  if (!toast || !toastMessage) return;
  toastMessage.textContent = message;
  toast.classList.remove("hidden");

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.add("hidden");
  }, 3200);
}

// Mobile menu toggle (works on both the form and success card views)
if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });
}

// Only attach form listeners when the form is on screen
// (after submitting, Flask shows the confirmation card instead)
if (reportForm) {
  const itemName = document.getElementById("itemName");
  const category = document.getElementById("category");
  const itemDate = document.getElementById("itemDate");
  const locationInput = document.getElementById("location");
  const description = document.getElementById("description");

  const itemImage = document.getElementById("itemImage");
  const uploadArea = document.getElementById("uploadArea");
  const uploadPrompt = document.getElementById("uploadPrompt");
  const imagePreview = document.getElementById("imagePreview");
  const previewImg = document.getElementById("previewImg");
  const previewFilename = document.getElementById("previewFilename");
  const removeImgBtn = document.getElementById("removeImgBtn");
  const itemImageError = document.getElementById("itemImageError");

  // Maximum allowed image size: 5 MB
  const MAX_IMAGE_SIZE = 5 * 1024 * 1024;
  const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];

  // Prevent choosing a future date (use local date so timezones match)
  const now = new Date();
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(
    now.getDate()
  ).padStart(2, "0")}`;
  itemDate.setAttribute("max", today);

  // Field error helpers
  function showError(inputEl, message) {
    const group = inputEl.closest(".form-group");
    const errorEl = document.getElementById(`${inputEl.id}Error`);
    if (group) group.classList.add("has-error");
    if (errorEl) errorEl.textContent = message;
  }

  function clearError(inputEl) {
    const group = inputEl.closest(".form-group");
    const errorEl = document.getElementById(`${inputEl.id}Error`);
    if (group) group.classList.remove("has-error");
    if (errorEl) errorEl.textContent = "";
  }

  // Optional image upload preview & validation
  function clearImageSelection() {
    itemImage.value = "";
    previewImg.src = "";
    previewFilename.textContent = "";
    imagePreview.classList.add("hidden");
    uploadPrompt.classList.remove("hidden");
    clearError(itemImage);
  }

  function handleImageFile(file) {
    if (!file) {
      clearImageSelection();
      return;
    }

    if (!ALLOWED_TYPES.includes(file.type)) {
      clearImageSelection();
      showError(itemImage, "Please upload a valid PNG, JPG, or WEBP image.");
      return;
    }

    if (file.size > MAX_IMAGE_SIZE) {
      clearImageSelection();
      showError(itemImage, "Image must be 5 MB or smaller.");
      return;
    }

    clearError(itemImage);

    // Preview selected photo right in the browser before submitting
    const reader = new FileReader();
    reader.onload = (event) => {
      previewImg.src = event.target.result;
      previewFilename.textContent = file.name;
      uploadPrompt.classList.add("hidden");
      imagePreview.classList.remove("hidden");
    };
    reader.readAsDataURL(file);
  }

  itemImage.addEventListener("change", () => {
    handleImageFile(itemImage.files[0]);
  });

  removeImgBtn.addEventListener("click", (event) => {
    event.stopPropagation();
    clearImageSelection();
  });

  uploadArea.addEventListener("dragover", (event) => {
    event.preventDefault();
    uploadArea.classList.add("drag-over");
  });

  uploadArea.addEventListener("dragleave", () => {
    uploadArea.classList.remove("drag-over");
  });

  uploadArea.addEventListener("drop", (event) => {
    event.preventDefault();
    uploadArea.classList.remove("drag-over");
    const file = event.dataTransfer.files[0];
    if (file) {
      if (typeof DataTransfer !== "undefined") {
        const dataTransfer = new DataTransfer();
        dataTransfer.items.add(file);
        itemImage.files = dataTransfer.files;
      }
      handleImageFile(file);
    }
  });

  // Clear inline errors as soon as the user updates a field
  [itemName, category, itemDate, locationInput, description].forEach((field) => {
    field.addEventListener("input", () => clearError(field));
    field.addEventListener("change", () => clearError(field));
  });

  // Validate required fields before submitting to Flask
  function validateForm() {
    let firstInvalid = null;

    const checkField = (field, errorMessage) => {
      if (!field.value.trim()) {
        showError(field, errorMessage);
        if (!firstInvalid) firstInvalid = field;
      } else {
        clearError(field);
      }
    };

    checkField(itemName, "Please enter the item name.");
    checkField(category, "Please select a category.");

    if (!itemDate.value) {
      showError(itemDate, "Please choose a date.");
      if (!firstInvalid) firstInvalid = itemDate;
    } else if (itemDate.value > today) {
      showError(itemDate, "Date cannot be in the future.");
      if (!firstInvalid) firstInvalid = itemDate;
    } else {
      clearError(itemDate);
    }

    checkField(locationInput, "Please enter the campus location.");

    if (description.value.trim().length < 10) {
      showError(description, "Please add a short description (at least 10 characters).");
      if (!firstInvalid) firstInvalid = description;
    } else {
      clearError(description);
    }

    if (itemImageError.textContent !== "") {
      if (!firstInvalid) firstInvalid = itemImage;
    }

    if (firstInvalid) {
      firstInvalid.focus();
      return false;
    }

    return true;
  }

  // Stop submission only if invalid; valid forms POST straight to Flask + SQLite
  reportForm.addEventListener("submit", (event) => {
    if (!validateForm()) {
      event.preventDefault();
    }
  });

  // Reset button clears inline errors and image preview
  reportForm.addEventListener("reset", () => {
    setTimeout(() => {
      [itemName, category, itemDate, locationInput, description].forEach(clearError);
      clearImageSelection();
    }, 0);
  });
}
