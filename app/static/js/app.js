document.addEventListener("DOMContentLoaded", () => {
  // Mobile drawer toggle (supports both sidebar workspace & public header)
  const toggle = document.getElementById("navToggle");
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("railBackdrop") || document.getElementById("sidebarBackdrop");
  const navLinks = document.getElementById("navLinks");

  if (toggle) {
    toggle.addEventListener("click", () => {
      if (sidebar) {
        sidebar.classList.toggle("open");
        if (backdrop) backdrop.classList.toggle("open");
      } else if (navLinks) {
        navLinks.classList.toggle("open");
      }
    });
  }

  if (backdrop && sidebar) {
    backdrop.addEventListener("click", () => {
      sidebar.classList.remove("open");
      backdrop.classList.remove("open");
    });
  }

  // Dismissible flash notices
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alert = btn.closest(".alert");
      if (alert) alert.remove();
    });
  });

  // Confirmation dialogs for destructive actions
  document.querySelectorAll("[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // Demo credential autofill on login page
  document.querySelectorAll("[data-fill-email]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const email = document.getElementById("email");
      const pwd = document.getElementById("password");
      if (email && pwd) {
        email.value = btn.dataset.fillEmail;
        pwd.value = btn.dataset.fillPassword;
        email.focus();
      }
    });
  });

  // Character counter for complaint description
  const desc = document.getElementById("description");
  const descCount = document.getElementById("descCount");
  if (desc && descCount) {
    const sync = () => {
      descCount.textContent = `${desc.value.length} characters`;
    };
    desc.addEventListener("input", sync);
    sync();
  }

  // Copy complaint ID helper
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const value = btn.dataset.copy;
      try {
        await navigator.clipboard.writeText(value);
        const orig = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(() => (btn.textContent = orig), 1500);
      } catch {
        window.prompt("Copy complaint ID:", value);
      }
    });
  });

  // Poll unread notifications badge
  const badge = document.getElementById("notifBadge");
  if (badge) {
    const poll = async () => {
      try {
        const res = await fetch("/api/notifications/unread-count", { credentials: "same-origin" });
        if (!res.ok) return;
        const data = await res.json();
        const count = Number(data.unread || 0);
        badge.textContent = count;
        badge.classList.toggle("hidden", count === 0);
      } catch {
        // Ignore transient offline errors
      }
    };
    setInterval(poll, 30000);
  }
});
