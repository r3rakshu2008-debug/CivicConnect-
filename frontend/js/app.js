(function () {
  "use strict";
  let firebaseHelperPromise;
  async function currentAuthHeaders() {
    if (!window.CivicFirebase) {
      if (!firebaseHelperPromise) {
        firebaseHelperPromise = new Promise((resolve, reject) => {
          const script = document.createElement("script");
          script.src = "/js/firebase-auth.js";
          script.onload = resolve;
          script.onerror = () => reject(new Error("Could not load authentication helper"));
          document.head.appendChild(script);
        });
      }
      await firebaseHelperPromise;
    }
    try {
      const auth = await window.CivicFirebase.getAuth();
      const user = auth.currentUser;
      return user ? { Authorization: `Bearer ${await user.getIdToken()}` } : {};
    } catch (_) {
      return {};
    }
  }

  const api = async (path, options = {}) => {
    const method = (options.method || "GET").toUpperCase();
    const requiresAuth = options.requiresAuth || (
      method !== "GET" && method !== "HEAD" && !path.includes("/complaints/analyze")
    );
    const authHeaders = requiresAuth ? await currentAuthHeaders() : {};
    const isFormData = options.body instanceof FormData;
    const { requiresAuth: unusedRequiresAuth, ...fetchOptions } = options;
    const response = await fetch(path, {
      ...fetchOptions,
      headers: {
        ...(!isFormData ? { "Content-Type": "application/json" } : {}),
        ...authHeaders,
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Request failed");
    return data;
  };

  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);

  function header(active = "") {
    return `
      <header class="topbar">
        <a class="brand" href="/index.html"><span class="brand-mark" aria-hidden="true"><svg viewBox="0 0 24 24" width="27" height="27" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><path d="m12 2.8 8.7 4.6v9.2L12 21.2l-8.7-4.6V7.4L12 2.8Z"/><path d="m3.3 7.4 8.7 4.7 8.7-4.7M12 12.1v9.1"/></svg></span><span>Civic<span class="brand-accent">Connect</span></span></a>
        <nav class="nav-links" id="primaryNav" aria-label="Primary navigation">
          <a class="nav-active" href="/index.html" data-i18n="nav.home">Home</a>
          <a href="/report.html" data-i18n="nav.report">Report Issue</a>
          <a href="/explore.html" data-i18n="nav.explore">Explore Issues</a>
          <a href="/map.html" data-i18n="nav.map">City Map</a>
          <a href="/about.html" data-i18n="nav.about">About</a>
        </nav>
        <div class="nav-actions">
          <a class="header-authority-login" href="/authority-login.html" data-i18n="nav.authorityLogin">Government Login</a>
          <select id="countrySelect" aria-label="Country" class="header-select">
            <option value="India">India</option><option value="United Kingdom">United Kingdom</option>
            <option value="United States">United States</option><option value="France">France</option>
            <option value="Germany">Germany</option><option value="Japan">Japan</option>
          </select>
          <select id="languageSelect" aria-label="Language" class="filter">
            <option value="en">English</option><option value="ta">தமிழ்</option>
            <option value="hi">हिन्दी</option><option value="ar">العربية</option>
            <option value="es">Español</option><option value="fr">Français</option>
          </select>
          <a class="header-login" href="/login.html" data-i18n="nav.login">Login</a>
          <a class="header-register" href="/register.html" data-i18n="nav.register">Register</a>
          <button class="menu-toggle" id="menuToggle" aria-expanded="false" aria-controls="primaryNav">☰</button>
        </div>
      </header>`;
  }

  function footer() {
    return `<footer class="site-footer"><div class="footer-grid">
      <div><h3>CivicConnect</h3><p>Report. Connect. Resolve.</p></div>
      <div><h3>Platform</h3><a href="/explore.html">Explore complaints</a><a href="/map.html">Geographic map</a><a href="/report.html">Report an issue</a></div>
      <div><h3>Roles</h3><a href="/authority-login.html">Authority portal</a><a href="/admin-login.html">Administrator</a></div>
      <div><h3>Information</h3><a href="/privacy.html">Privacy</a><a href="/accessibility.html">Accessibility</a></div>
    </div></footer>`;
  }

  function toast(message) {
    let region = document.querySelector(".toast-region");
    if (!region) {
      region = document.createElement("div");
      region.className = "toast-region";
      document.body.appendChild(region);
    }
    const item = document.createElement("div");
    item.className = "toast";
    item.setAttribute("role", "status");
    item.textContent = message;
    region.appendChild(item);
    setTimeout(() => item.remove(), 4200);
  }

  function statusBadge(status) {
    const normalized = status.toLowerCase().replace(" ", "-");
    return `<span class="badge badge-${escapeHtml(normalized)}">${escapeHtml(status)}</span>`;
  }

  function urgencyBadge(urgency) {
    const normalized = String(urgency).toLowerCase();
    const safeUrgency = ["high", "moderate", "low"].includes(normalized) ? normalized : "low";
    return `<span class="badge badge-${safeUrgency}">${escapeHtml(urgency)}</span>`;
  }

  async function applyLanguage(language) {
    let resources = {};
    try {
      const response = await fetch(`/languages/${language}.json`, { cache: "no-store" });
      if (response.ok) resources = await response.json();
    } catch (_) {
      resources = {};
    }
    if (!Object.keys(resources).length) {
      try {
        const fallback = await fetch("/languages/en.json", { cache: "no-store" });
        if (fallback.ok) resources = await fallback.json();
      } catch (_) {}
    }
    document.documentElement.lang = language;
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      const key = element.dataset.i18n;
      if (resources[key]) element.textContent = resources[key];
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((element) => {
      const key = element.dataset.i18nPlaceholder;
      if (resources[key]) element.placeholder = resources[key];
    });
  }

  function initShell() {
    const slot = document.querySelector("[data-shell]");
    if (slot) slot.innerHTML = header() + slot.innerHTML + footer();
    document.getElementById("menuToggle")?.addEventListener("click", (event) => {
      const nav = document.getElementById("primaryNav");
      nav.classList.toggle("open");
      event.currentTarget.setAttribute("aria-expanded", nav.classList.contains("open"));
    });
    const select = document.getElementById("languageSelect");
    const savedLanguage = localStorage.getItem("civic_language") || "en";
    const language = select && Array.from(select.options).some((option) => option.value === savedLanguage)
      ? savedLanguage : "en";
    localStorage.setItem("civic_language", language);
    const country = document.getElementById("countrySelect");
    if (country) {
      country.value = localStorage.getItem("civic_country") || "India";
      country.addEventListener("change", () => {
        localStorage.setItem("civic_country", country.value);
        toast("Country preference saved");
      });
    }
    if (select) {
      select.value = language;
      select.addEventListener("change", async () => {
        localStorage.setItem("civic_language", select.value);
        document.documentElement.dir = ["ar", "ur"].includes(select.value) ? "rtl" : "ltr";
        await applyLanguage(select.value);
        toast("Language changed");
      });
      document.documentElement.dir = ["ar", "ur"].includes(language) ? "rtl" : "ltr";
      applyLanguage(language);
    }
    initAccountNavigation();
  }

  function initAccountNavigation() {
    const isAuthority = Boolean(sessionStorage.getItem("civic_authority_application"));
    const isAdmin = Boolean(sessionStorage.getItem("civic_admin_session"));
    const isCitizen = Boolean(localStorage.getItem("civic_user_email"));
    if (!isAuthority && !isAdmin && !isCitizen) return;
    currentAuthHeaders().then((headers) => {
      if (!headers.Authorization) return;
      const login = document.querySelector(".header-login");
      const register = document.querySelector(".header-register");
      if (login) {
        login.href = isAuthority ? "/authority-dashboard.html" : isAdmin ? "/admin.html" : "/dashboard.html";
        login.textContent = isAuthority ? "Authority workspace" : isAdmin ? "Admin workspace" : "My dashboard";
      }
      if (register) {
        register.href = "#sign-out";
        register.textContent = "Sign out";
        register.addEventListener("click", async (event) => {
          event.preventDefault();
          try {
            const auth = await window.CivicFirebase.getAuth();
            await auth.signOut();
            localStorage.removeItem("civic_user_email");
            localStorage.removeItem("civic_demo_user");
            sessionStorage.removeItem("civic_authority_application");
            sessionStorage.removeItem("civic_admin_session");
            location.href = "/index.html";
          } catch (error) {
            toast(error.message);
          }
        });
      }
    });
  }

  function initAnalytics() {
    const roots = document.querySelectorAll("[data-analytics]");
    roots.forEach(async (root) => {
      try {
        const data = await api("/api/analytics");
        root.innerHTML = `
          <div class="grid-4">
            <div class="panel stat"><strong>${data.total}</strong><span>Total complaints</span></div>
            <div class="panel stat"><strong>${data.pending}</strong><span>Pending</span></div>
            <div class="panel stat"><strong>${data.in_progress}</strong><span>In progress</span></div>
            <div class="panel stat"><strong>${data.resolved}</strong><span>Resolved</span></div>
          </div>`;
      } catch (error) {
        root.textContent = `Analytics unavailable: ${error.message}`;
      }
    });
  }

  window.Civic = { api, toast, escapeHtml, statusBadge, urgencyBadge };
  initShell();
  initAnalytics();
})();
