/* ==================================================
   CampusFind — Admin Login & Dashboard Script
   Uses textContent everywhere to avoid XSS injection.
   ================================================== */

// 1. Mobile Navigation Menu Toggle
const menuToggle = document.getElementById("menuToggle");
const navLinks = document.getElementById("navLinks");

if (menuToggle && navLinks) {
  menuToggle.addEventListener("click", () => {
    const isOpen = navLinks.classList.toggle("open");
    menuToggle.setAttribute("aria-expanded", String(isOpen));
  });
}

// 2. Admin Login Client-Side Validation
const adminLoginForm = document.getElementById("adminLoginForm");
if (adminLoginForm) {
  const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const email = document.getElementById("email");
  const password = document.getElementById("password");

  const showError = (inputEl, message) => {
    const group = inputEl.closest(".form-group");
    const errorEl = document.getElementById(`${inputEl.id}Error`);
    if (group) group.classList.add("has-error");
    if (errorEl) errorEl.textContent = message;
  };

  const clearError = (inputEl) => {
    const group = inputEl.closest(".form-group");
    const errorEl = document.getElementById(`${inputEl.id}Error`);
    if (group) group.classList.remove("has-error");
    if (errorEl) errorEl.textContent = "";
  };

  [email, password].forEach((field) => {
    field.addEventListener("input", () => clearError(field));
  });

  adminLoginForm.addEventListener("submit", (event) => {
    let firstInvalid = null;

    if (!emailPattern.test(email.value.trim())) {
      showError(email, "Please enter a valid administrator email.");
      firstInvalid = email;
    }

    if (!password.value) {
      showError(password, "Please enter your password.");
      if (!firstInvalid) firstInvalid = password;
    }

    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
    }
  });
}

// 3. Auto-submit filter dropdowns for responsive admin filtering
const adminFilterForm = document.getElementById("adminFilterForm");
if (adminFilterForm) {
  adminFilterForm.querySelectorAll("select").forEach((selectEl) => {
    selectEl.addEventListener("change", () => {
      adminFilterForm.submit();
    });
  });
}

// 4. Shared Modal Helpers
function openModal(modalEl) {
  if (!modalEl) return;
  modalEl.classList.remove("hidden");
  document.body.style.overflow = "hidden";
}

function closeModal(modalEl) {
  if (!modalEl) return;
  modalEl.classList.add("hidden");
  document.body.style.overflow = "";
}

// 5. Report Details Modal
const detailModal = document.getElementById("adminDetailModal");
if (detailModal) {
  const detailTypePill = document.getElementById("detailTypePill");
  const detailApprovalPill = document.getElementById("detailApprovalPill");
  const detailStatusPill = document.getElementById("detailStatusPill");
  const detailImageWrap = document.getElementById("detailImageWrap");
  const detailImage = document.getElementById("detailImage");
  const detailTitle = document.getElementById("detailTitle");
  const detailDescription = document.getElementById("detailDescription");
  const detailId = document.getElementById("detailId");
  const detailCategory = document.getElementById("detailCategory");
  const detailLocation = document.getElementById("detailLocation");
  const detailDate = document.getElementById("detailDate");
  const detailReporter = document.getElementById("detailReporter");
  const detailReporterEmail = document.getElementById("detailReporterEmail");
  const detailClaims = document.getElementById("detailClaims");
  const detailReviewed = document.getElementById("detailReviewed");

  const closeDetail = () => closeModal(detailModal);

  document.getElementById("detailCloseBtn").addEventListener("click", closeDetail);
  document.getElementById("detailDoneBtn").addEventListener("click", closeDetail);
  detailModal.addEventListener("click", (event) => {
    if (event.target === detailModal) closeDetail();
  });

  document.querySelectorAll(".js-view-report").forEach((btn) => {
    btn.addEventListener("click", () => {
      const data = btn.dataset;
      const typeValue = (data.type || "lost").toLowerCase();
      const approvalValue = (data.approval || "Pending").toLowerCase();
      const reportStatusValue = (data.reportStatus || "Open").toLowerCase();

      detailTypePill.textContent = typeValue === "found" ? "Found" : "Lost";
      detailTypePill.className = `status-pill status-${typeValue === "found" ? "found" : "lost"}`;

      detailApprovalPill.textContent = data.approval || "Pending";
      detailApprovalPill.className = `status-pill status-${approvalValue}`;

      detailStatusPill.textContent = data.reportStatus || "Open";
      detailStatusPill.className = `status-pill status-item-${reportStatusValue}`;

      detailTitle.textContent = data.name || "";
      detailDescription.textContent = data.description || "";
      detailId.textContent = `#${data.id || "-"}`;
      detailCategory.textContent = data.category || "-";
      detailLocation.textContent = data.location || "-";
      detailDate.textContent = data.date || "-";
      detailReporter.textContent = data.reporter || "Pre-login Report";
      detailReporterEmail.textContent = data.reporterEmail || "Not linked";

      const totalClaims = Number(data.claims || 0);
      const pendingClaims = Number(data.pendingClaims || 0);
      if (totalClaims > 0) {
        detailClaims.textContent =
          pendingClaims > 0
            ? `${totalClaims} (${pendingClaims} pending)`
            : `${totalClaims}`;
      } else {
        detailClaims.textContent = "None";
      }

      if (data.reviewedAt) {
        detailReviewed.textContent = data.reviewedBy
          ? `${data.reviewedBy} (${data.reviewedAt})`
          : data.reviewedAt;
      } else {
        detailReviewed.textContent = "Not reviewed yet";
      }

      const imageUrl = data.imageUrl || "";
      if (imageUrl.startsWith("/static/")) {
        detailImage.src = imageUrl;
        detailImage.alt = data.name || "Reported item photo";
        detailImageWrap.classList.remove("hidden");
      } else {
        detailImage.removeAttribute("src");
        detailImageWrap.classList.add("hidden");
      }

      openModal(detailModal);
    });
  });
}

// 6. Delete Confirmation Modal
const deleteModal = document.getElementById("adminDeleteModal");
if (deleteModal) {
  const deleteForm = document.getElementById("adminDeleteForm");
  const deleteTitle = document.getElementById("deleteModalTitle");
  const deleteDesc = document.getElementById("deleteModalDesc");
  const deleteClaimWarning = document.getElementById("deleteClaimWarning");

  const closeDelete = () => closeModal(deleteModal);

  document.getElementById("deleteCloseBtn").addEventListener("click", closeDelete);
  document.getElementById("deleteCancelBtn").addEventListener("click", closeDelete);
  deleteModal.addEventListener("click", (event) => {
    if (event.target === deleteModal) closeDelete();
  });

  document.querySelectorAll(".js-delete-report").forEach((btn) => {
    btn.addEventListener("click", () => {
      const deleteUrl = btn.dataset.deleteUrl || "";
      if (!deleteUrl.startsWith("/admin/reports/")) return;

      const itemName = btn.dataset.itemName || "this report";
      const itemId = btn.dataset.itemId || "";
      const claimCount = Number(btn.dataset.claimCount || 0);

      deleteForm.action = deleteUrl;
      deleteTitle.textContent = `Delete Report #${itemId}?`;
      deleteDesc.textContent = `You are about to permanently delete "${itemName}". This action cannot be undone.`;

      if (claimCount > 0) {
        deleteClaimWarning.textContent = `Note: This report has ${claimCount} linked claim${claimCount === 1 ? "" : "s"} which will also be removed.`;
        deleteClaimWarning.classList.remove("hidden");
      } else {
        deleteClaimWarning.textContent = "";
        deleteClaimWarning.classList.add("hidden");
      }

      openModal(deleteModal);
    });
  });
}

// 7. Close open modal on Escape key
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (detailModal && !detailModal.classList.contains("hidden")) {
    closeModal(detailModal);
  }
  if (deleteModal && !deleteModal.classList.contains("hidden")) {
    closeModal(deleteModal);
  }
});
