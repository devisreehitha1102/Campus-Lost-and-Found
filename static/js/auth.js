/* ==================================================
   CampusFind — Auth, Claim & Dashboard Script
   Handles mobile navbar toggle and instant validation
   on register.html, login.html, and claim-item.html.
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

// 2. Shared Field Error Helpers
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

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

// 3. Registration Form Client-Side Validation
const registerForm = document.getElementById("registerForm");
if (registerForm) {
  const fullName = document.getElementById("fullName");
  const email = document.getElementById("email");
  const password = document.getElementById("password");
  const confirmPassword = document.getElementById("confirmPassword");

  [fullName, email, password, confirmPassword].forEach((field) => {
    field.addEventListener("input", () => clearError(field));
  });

  registerForm.addEventListener("submit", (event) => {
    let firstInvalid = null;

    if (fullName.value.trim().length < 2) {
      showError(fullName, "Please enter your full name.");
      if (!firstInvalid) firstInvalid = fullName;
    }

    if (!emailPattern.test(email.value.trim())) {
      showError(email, "Please enter a valid college email.");
      if (!firstInvalid) firstInvalid = email;
    }

    if (password.value.length < 8) {
      showError(password, "Password must be at least 8 characters long.");
      if (!firstInvalid) firstInvalid = password;
    }

    if (!confirmPassword.value) {
      showError(confirmPassword, "Please confirm your password.");
      if (!firstInvalid) firstInvalid = confirmPassword;
    } else if (password.value !== confirmPassword.value) {
      showError(confirmPassword, "Passwords do not match.");
      if (!firstInvalid) firstInvalid = confirmPassword;
    }

    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
    }
  });
}

// 4. Login Form Client-Side Validation
const loginForm = document.getElementById("loginForm");
if (loginForm) {
  const email = document.getElementById("email");
  const password = document.getElementById("password");

  [email, password].forEach((field) => {
    field.addEventListener("input", () => clearError(field));
  });

  loginForm.addEventListener("submit", (event) => {
    let firstInvalid = null;

    if (!emailPattern.test(email.value.trim())) {
      showError(email, "Please enter a valid college email.");
      if (!firstInvalid) firstInvalid = email;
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

// 5. Claim Verification Form Client-Side Validation
const claimForm = document.getElementById("claimForm");
if (claimForm) {
  const verificationDetails = document.getElementById("verificationDetails");
  verificationDetails.addEventListener("input", () => clearError(verificationDetails));

  claimForm.addEventListener("submit", (event) => {
    if (verificationDetails.value.trim().length < 15) {
      event.preventDefault();
      showError(
        verificationDetails,
        "Please provide clear ownership details (at least 15 characters)."
      );
      verificationDetails.focus();
    }
  });
}
