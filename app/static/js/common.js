/* CaudyClood - utilitaires communs à l'interface web */
(function () {
  "use strict";

  const CC = {};

  CC.escapeHtml = function (value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  };

  CC.formatBytes = function (bytes, decimals) {
    const n = Number(bytes || 0);
    if (!isFinite(n) || n <= 0) return "0 o";
    const units = ["o", "Ko", "Mo", "Go", "To", "Po"];
    const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
    const value = n / Math.pow(1024, i);
    return value.toFixed(i === 0 ? 0 : (decimals == null ? 1 : decimals)) + " " + units[i];
  };

  CC.parseDate = function (value) {
    if (value instanceof Date) return value;
    if (typeof value !== "string") return new Date(value);
    const trimmed = value.trim();
    if (!trimmed) return new Date(NaN);
    if (/[zZ]$|[+-]\d\d:?\d\d$/.test(trimmed)) return new Date(trimmed);
    // Sans fuseau : heure locale « murale » (ex. date EXIF de prise de vue).
    return new Date(trimmed.replace(" ", "T"));
  };

  CC.formatDate = function (value, withTime) {
    if (!value) return "—";
    const date = CC.parseDate(value);
    if (isNaN(date.getTime())) return String(value);
    const options = { day: "2-digit", month: "short", year: "numeric" };
    if (withTime !== false) {
      options.hour = "2-digit";
      options.minute = "2-digit";
    }
    return new Intl.DateTimeFormat("fr-FR", options).format(date);
  };

  CC.relativeDate = function (value) {
    if (!value) return "jamais";
    const date = CC.parseDate(value);
    if (isNaN(date.getTime())) return "—";
    const diff = Math.round((Date.now() - date.getTime()) / 1000);
    if (diff < 45) return "à l'instant";
    if (diff < 3600) return "il y a " + Math.round(diff / 60) + " min";
    if (diff < 86400) return "il y a " + Math.round(diff / 3600) + " h";
    if (diff < 86400 * 7) return "il y a " + Math.round(diff / 86400) + " j";
    return CC.formatDate(date, false);
  };

  CC.formatDuration = function (seconds) {
    const s = Math.max(0, Number(seconds || 0));
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d) return d + " j " + h + " h";
    if (h) return h + " h " + m + " min";
    return m + " min";
  };

  CC.toast = function (message, type, timeout) {
    let stack = document.getElementById("toasts");
    if (!stack) {
      stack = document.createElement("div");
      stack.id = "toasts";
      stack.className = "toast-stack";
      document.body.appendChild(stack);
    }
    const toast = document.createElement("div");
    toast.className = "toast " + (type || "info");
    toast.textContent = message;
    stack.appendChild(toast);
    setTimeout(function () {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(6px)";
      toast.style.transition = "opacity .2s, transform .2s";
      setTimeout(function () { toast.remove(); }, 220);
    }, timeout || 4200);
  };

  CC.api = async function (path, options) {
    options = options || {};
    const init = {
      method: options.method || "GET",
      headers: Object.assign({ "Accept": "application/json" }, options.headers || {}),
      credentials: "same-origin",
    };
    if (options.body !== undefined) {
      if (options.body instanceof FormData) {
        init.body = options.body;
      } else {
        init.headers["Content-Type"] = "application/json";
        init.body = typeof options.body === "string" ? options.body : JSON.stringify(options.body);
      }
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (error) {
      throw new Error("Serveur injoignable. Vérifiez la connexion.");
    }
    let data = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try { data = await response.json(); } catch (e) { data = null; }
    } else {
      try { data = await response.text(); } catch (e) { data = null; }
    }
    if (!response.ok) {
      if (response.status === 401 && location.pathname !== "/login") {
        location.href = "/login";
      }
      let message = "Erreur " + response.status;
      if (data && typeof data === "object" && data.detail) {
        if (typeof data.detail === "string") message = data.detail;
        else if (data.detail.message) message = data.detail.message;
        else message = JSON.stringify(data.detail);
      } else if (typeof data === "string" && data) {
        message = data;
      }
      const error = new Error(message);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  };

  CC.copy = async function (text, successMessage) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const area = document.createElement("textarea");
        area.value = text;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      CC.toast(successMessage || "Copié dans le presse-papiers.", "success");
      return true;
    } catch (e) {
      CC.toast("Copie impossible. Sélectionnez le texte manuellement.", "error");
      return false;
    }
  };

  CC.openModal = function (id) {
    const modal = document.getElementById(id);
    if (modal) modal.hidden = false;
  };

  CC.closeModal = function (id) {
    const modal = document.getElementById(id);
    if (modal) modal.hidden = true;
  };

  CC.initTheme = function () {
    const toggle = document.getElementById("themeToggle");
    const root = document.documentElement;
    const apply = function (mode) {
      const dark = mode === "dark" || (mode === "auto" && window.matchMedia("(prefers-color-scheme: dark)").matches);
      root.dataset.theme = dark ? "dark" : "light";
      root.dataset.themeMode = mode;
    };
    if (toggle) {
      toggle.addEventListener("click", function () {
        const current = root.dataset.theme === "dark" ? "dark" : "light";
        const next = current === "dark" ? "light" : "dark";
        localStorage.setItem("cc-theme", next);
        apply(next);
        toggle.title = next === "dark" ? "Passer en thème clair" : "Passer en thème sombre";
      });
    }
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = function () {
      if ((localStorage.getItem("cc-theme") || "auto") === "auto") apply("auto");
    };
    if (media.addEventListener) media.addEventListener("change", listener);
  };

  CC.initLayout = function () {
    const sidebar = document.getElementById("sidebar");
    const overlay = document.getElementById("overlay");
    const toggle = document.getElementById("menuToggle");
    const close = function () {
      if (sidebar) sidebar.classList.remove("open");
      if (overlay) overlay.hidden = true;
    };
    if (toggle) {
      toggle.addEventListener("click", function () {
        if (sidebar) sidebar.classList.toggle("open");
        if (overlay) overlay.hidden = !sidebar.classList.contains("open");
      });
    }
    if (overlay) overlay.addEventListener("click", close);
    const logout = document.getElementById("logoutBtn");
    if (logout) {
      logout.addEventListener("click", async function () {
        try { await CC.api("/api/auth/logout", { method: "POST" }); } catch (e) {}
        location.href = "/login";
      });
    }
    document.querySelectorAll("[data-close-modal]").forEach(function (el) {
      el.addEventListener("click", function () {
        const modal = el.closest(".modal");
        if (modal) modal.hidden = true;
      });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        document.querySelectorAll(".modal:not([hidden]), .lightbox:not([hidden])").forEach(function (el) {
          el.hidden = true;
        });
      }
    });
  };

  window.CC = CC;
  document.addEventListener("DOMContentLoaded", function () {
    CC.initTheme();
    CC.initLayout();
  });
})();