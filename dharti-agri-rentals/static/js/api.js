/* Shared API, formatting, modal, and toast helpers for Dharti Agri Rentals */

const Dharti = {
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
    return `<svg viewBox="0 0 ${size} ${size}" width="92" height="92" style="background:#fff;padding:4px;border:1px solid #dfd9cb;border-radius:6px" aria-label="UPI payment QR preview">${rects}</svg>`;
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
};

document.addEventListener("click", (e) => {
  if (e.target.classList.contains("modal-backdrop")) {
    e.target.classList.remove("open");
  }
});
