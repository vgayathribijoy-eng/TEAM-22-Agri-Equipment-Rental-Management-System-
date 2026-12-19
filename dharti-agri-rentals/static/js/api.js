/* Shared API, formatting, modal, and toast helpers for Dharti Agri Rentals */

const Dharti = {
  THEME_KEY: "dharti-theme",

  getTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    if (attr === "dark" || attr === "light") return attr;
    try {
      const saved = localStorage.getItem(this.THEME_KEY);
      if (saved === "dark" || saved === "light") return saved;
    } catch (_) {}
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  },

  applyTheme(theme, persist = false) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    document.documentElement.style.colorScheme = next;
    if (persist) {
      try {
        localStorage.setItem(this.THEME_KEY, next);
      } catch (_) {}
    }
    this.syncThemeToggle(next);
  },

  syncThemeToggle(theme) {
    const btn = document.getElementById("theme-toggle");
    if (!btn) return;
    const isDark = theme === "dark";
    const labelText = isDark ? "Light" : "Dark";
    const actionLabel = isDark ? "Switch to light mode" : "Switch to dark mode";
    btn.setAttribute("aria-label", actionLabel);
    btn.setAttribute("aria-pressed", String(isDark));
    btn.setAttribute("title", actionLabel);
    const labelEl = btn.querySelector(".theme-toggle-label");
    if (labelEl) labelEl.textContent = labelText;
  },

  toggleTheme() {
    const root = document.documentElement;
    root.classList.add("theme-transitioning");
    const next = this.getTheme() === "dark" ? "light" : "dark";
    this.applyTheme(next, true);
    window.clearTimeout(this._themeTimer);
    this._themeTimer = window.setTimeout(() => {
      root.classList.remove("theme-transitioning");
    }, 280);
  },

  initTheme() {
    this.applyTheme(this.getTheme(), false);
    const btn = document.getElementById("theme-toggle");
    if (btn && !btn.dataset.themeBound) {
      btn.dataset.themeBound = "true";
      btn.addEventListener("click", () => this.toggleTheme());
    }
    if (window.matchMedia && !this._mqBound) {
      this._mqBound = true;
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const onChange = (e) => {
        let saved = null;
        try {
          saved = localStorage.getItem(this.THEME_KEY);
        } catch (_) {}
        if (saved !== "dark" && saved !== "light") {
          this.applyTheme(e.matches ? "dark" : "light", false);
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onChange);
      } else if (typeof mq.addListener === "function") {
        mq.addListener(onChange);
      }
    }
    // Sync across open tabs when localStorage changes
    if (!this._storageBound) {
      this._storageBound = true;
      window.addEventListener("storage", (e) => {
        if (e.key === this.THEME_KEY && (e.newValue === "dark" || e.newValue === "light")) {
          this.applyTheme(e.newValue, false);
        }
      });
    }
  },

  async api(url, options = {}) {
    const config = {
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    };
    if (config.body && typeof config.body !== "string") {
      config.body = JSON.stringify(config.body);
    }
    const resp = await fetch(url, config);
    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json() : null;
    if (!resp.ok) {
      const err = new Error((data && data.error) || `Request failed (${resp.status})`);
      err.status = resp.status;
      err.data = data;
      throw err;
    }
    return data;
  },

  inr(amount) {
    const num = Number(amount || 0);
    return "₹" + num.toLocaleString("en-IN", { maximumFractionDigits: num % 1 === 0 ? 0 : 2 });
  },

  fmtDate(iso) {
    if (!iso) return "—";
    const parts = iso.split(" ")[0].split("-");
    if (parts.length !== 3) return iso;
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
  },

  esc(str) {
    const div = document.createElement("div");
    div.textContent = str == null ? "" : String(str);
    return div.innerHTML;
  },

  toast(message, type = "info") {
    let wrap = document.getElementById("toast-container");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "toast-container";
      wrap.className = "toast-container";
      document.body.appendChild(wrap);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    wrap.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 4500);
  },

  statusBadge(status) {
    const map = {
      confirmed: ["badge-blue", "Confirmed"],
      in_progress: ["badge-amber", "In Progress"],
      completed: ["badge-green", "Completed"],
      cancelled: ["badge-slate", "Cancelled"],
      paid: ["badge-green", "Paid"],
      partial: ["badge-amber", "Partial"],
      unpaid: ["badge-red", "Unpaid"],
      active: ["badge-green", "Active"],
      maintenance: ["badge-amber", "Maintenance"],
      on_leave: ["badge-amber", "On Leave"],
      retired: ["badge-slate", "Retired"],
      inactive: ["badge-slate", "Inactive"],
    };
    const [cls, label] = map[status] || ["badge-slate", status];
    return `<span class="badge ${cls}">${this.esc(label)}</span>`;
  },

  categoryLabel(cat) {
    const map = {
      tractor: "Tractor",
      seed_drill: "Seed Drill",
      combine_harvester: "Combine Harvester",
      straw_reaper: "Straw Reaper",
      battery_sprayer: "Battery Sprayer",
      water_pump: "Water Pump",
    };
    return map[cat] || cat;
  },

  expenseLabel(cat) {
    const map = {
      diesel: "Diesel",
      repair: "Repair",
      maintenance: "Maintenance",
      operator_wage: "Operator Wage",
      oil_filter: "Oil & Filter",
      transport: "Transport",
      other: "Other",
    };
    return map[cat] || cat;
  },

  smsTypeLabel(type) {
    const map = {
      booking_confirmation: "Booking Confirmation",
      payment_reminder: "Payment Reminder",
      payment_receipt: "Payment Receipt",
      status_update: "Status Update",
    };
    return map[type] || type;
  },

  openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("open");
  },

  closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove("open");
  },

  async logout() {
    try {
      await this.api("/api/auth/logout", { method: "POST" });
    } finally {
      window.location.href = "/";
    }
  },

  renderUpiQrSvg(upiId, amount) {
    // Crisp deterministic visual QR-style badge (with exact UPI ID & tap-to-pay deep link nearby)
    const cells = 11;
    const size = 96;
    const step = size / cells;
    let seed = 0;
    const txt = `${upiId}|${amount}`;
    for (let i = 0; i < txt.length; i++) seed = (seed * 31 + txt.charCodeAt(i)) % 999983;
    let rects = "";
    const finder = (r, c) => (r < 3 && c < 3) || (r < 3 && c >= cells - 3) || (r >= cells - 3 && c < 3);
    for (let r = 0; r < cells; r++) {
      for (let c = 0; c < cells; c++) {
        seed = (seed * 1103515245 + 12345) & 0x7fffffff;
        const fill = finder(r, c)
          ? !((r === 1 && c === 1) || (r === 1 && c === cells - 2) || (r === cells - 2 && c === 1))
          : (seed % 10) < 5;
        if (fill) {
          rects += `<rect x="${(c * step).toFixed(1)}" y="${(r * step).toFixed(1)}" width="${step.toFixed(1)}" height="${step.toFixed(1)}" fill="#1b4332"/>`;
        }
      }
    }
    return `<svg viewBox="0 0 ${size} ${size}" width="92" height="92" style="background:#fff;padding:4px;border:1px solid var(--border-strong);border-radius:6px" aria-label="UPI payment QR preview">${rects}</svg>`;
  },

  initTabs(containerSelector = "body") {
    const root = document.querySelector(containerSelector) || document;
    root.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.tab;
        root.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        root.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        const panel = document.getElementById(target);
        if (panel) panel.classList.add("active");
      });
    });
  },

  paginateTable(wrapEl, items, renderTableHtml, pageSize = 10) {
    if (!wrapEl) return;
    const list = Array.isArray(items) ? items : [];
    const total = list.length;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    let page = parseInt(wrapEl.dataset.page || "1", 10);
    if (!Number.isFinite(page) || page < 1) page = 1;
    if (page > totalPages) page = totalPages;

    function draw(nextPage) {
      page = Math.min(totalPages, Math.max(1, nextPage));
      wrapEl.dataset.page = String(page);
      const start = (page - 1) * pageSize;
      const slice = list.slice(start, start + pageSize);
      let html = renderTableHtml(slice, start);

      if (total > pageSize) {
        const end = Math.min(total, start + slice.length);
        const pages = [];
        for (let p = 1; p <= totalPages; p++) {
          if (p === 1 || p === totalPages || Math.abs(p - page) <= 1) {
            pages.push(p);
          } else if (pages[pages.length - 1] !== "...") {
            pages.push("...");
          }
        }
        html += `
          <div class="pagination-bar no-print">
            <span class="pagination-info">Showing ${start + 1}–${end} of ${total}</span>
            <div class="pagination-btns">
              <button type="button" class="btn btn-outline btn-sm" data-pg="${page - 1}" ${page <= 1 ? "disabled" : ""}>Prev</button>
              ${pages.map((p) => p === "..."
                ? `<span class="pagination-dots">…</span>`
                : `<button type="button" class="btn ${p === page ? "btn-primary" : "btn-outline"} btn-sm" data-pg="${p}">${p}</button>`
              ).join("")}
              <button type="button" class="btn btn-outline btn-sm" data-pg="${page + 1}" ${page >= totalPages ? "disabled" : ""}>Next</button>
            </div>
          </div>`;
      }

      wrapEl.innerHTML = html;
      if (total > pageSize) {
        wrapEl.querySelectorAll("[data-pg]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const target = parseInt(btn.dataset.pg, 10);
            if (!btn.disabled && Number.isFinite(target)) draw(target);
          });
        });
      }
    }

    draw(page);
  },
};

document.addEventListener("click", (e) => {
  if (e.target.classList.contains("modal-backdrop")) {
    e.target.classList.remove("open");
  }
});

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => Dharti.initTheme());
} else {
  Dharti.initTheme();
}
