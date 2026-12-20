/* Live Machine & Operator Schedule (/availability)
 * Renders Staff View (admin/owner timeline grid) or Customer View (simple category cards).
 */

(function () {
  const user = window.CURRENT_USER || {};
  const isStaff = user.role === "admin" || user.role === "owner" || user.role === "executive";

  const dateInput = document.getElementById("avail-date-input");
  const prevBtn = document.getElementById("avail-prev-day");
  const todayBtn = document.getElementById("avail-today-btn");
  const nextBtn = document.getElementById("avail-next-day");
  const serviceSelect = document.getElementById("avail-service-filter");
  const timePillsEl = document.getElementById("avail-time-pills");
  const refreshBtn = document.getElementById("avail-refresh-btn");
  const updatedLabel = document.getElementById("avail-updated-label");
  const boardArea = document.getElementById("avail-board-area");

  const AUTO_REFRESH_MS = 30000;

  function todayIso() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function nowMinutes() {
    const now = new Date();
    return now.getHours() * 60 + now.getMinutes();
  }

  function isPastHour(dateIso, hour) {
    if (dateIso < todayIso()) return true;
    if (dateIso > todayIso()) return false;
    return hour * 60 < nowMinutes();
  }

  function firstBookableHour(dateIso) {
    for (let h = 6; h <= 19; h++) {
      if (!isPastHour(dateIso, h)) return h;
    }
    return null;
  }

  function shiftIsoDate(iso, deltaDays) {
    const [y, m, d] = iso.split("-").map(Number);
    const dt = new Date(y, m - 1, d + deltaDays);
    const ny = dt.getFullYear();
    const nm = String(dt.getMonth() + 1).padStart(2, "0");
    const nd = String(dt.getDate()).padStart(2, "0");
    return `${ny}-${nm}-${nd}`;
  }

  function fmtHourShort(hour) {
    if (hour === 0) return "12 AM";
    if (hour < 12) return `${hour} AM`;
    if (hour === 12) return "12 PM";
    return `${hour - 12} PM`;
  }

  function fmtHourLong(hour) {
    if (hour === 0) return "12:00 AM";
    if (hour < 12) return `${hour}:00 AM`;
    if (hour === 12) return "12:00 PM";
    return `${hour - 12}:00 PM`;
  }

  function fmtClockNow() {
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const ss = String(now.getSeconds()).padStart(2, "0");
    return `Updated ${hh}:${mm}:${ss}`;
  }

  function serviceCodeForCategory(category) {
    if (category === "tractor") return "tractor_rotavator";
    if (category === "battery_sprayer" || category === "water_pump") return "small_tools";
    return category;
  }

  function bookingUrlForStaffCell(machine, dateIso, timeStr) {
    const params = new URLSearchParams();
    params.set("service", serviceCodeForCategory(machine.category));
    params.set("date", dateIso);
    params.set("time", timeStr);
    params.set("machine_id", String(machine.id));
    if (machine.category === "battery_sprayer" || machine.category === "water_pump") {
      params.set("tool_category", machine.category);
    }
    return `/customer?${params.toString()}`;
  }

  function bookingUrlForCustomerCard(serviceCode, dateIso, timeStr, category) {
    const params = new URLSearchParams();
    params.set("service", serviceCode);
    params.set("date", dateIso);
    params.set("time", timeStr);
    if (category === "battery_sprayer" || category === "water_pump") {
      params.set("tool_category", category);
    }
    return `/customer?${params.toString()}`;
  }

  const state = {
    date: todayIso(),
    serviceCode: "",
    selectedHour: 8, // default 8 AM for customer view
    servicesLoaded: false,
    board: null,
    fetching: false,
  };

  // Honor optional URL params (clamp past dates to today)
  const qp = new URLSearchParams(window.location.search);
  if (qp.get("date") && /^\d{4}-\d{2}-\d{2}$/.test(qp.get("date"))) {
    state.date = qp.get("date") < todayIso() ? todayIso() : qp.get("date");
  }
  if (qp.get("service_code")) {
    state.serviceCode = qp.get("service_code");
  } else if (qp.get("service")) {
    state.serviceCode = qp.get("service");
  }
  dateInput.min = todayIso();
  dateInput.value = state.date;

  const initValidHour = firstBookableHour(state.date);
  if (initValidHour !== null && isPastHour(state.date, state.selectedHour)) {
    state.selectedHour = initValidHour;
  }

  function populateServiceOptions(services) {
    if (state.servicesLoaded || !serviceSelect || !Array.isArray(services)) return;
    state.servicesLoaded = true;
    const defaultLabel = isStaff ? "All Machines" : "All Machine Types";
    serviceSelect.innerHTML = `<option value="">${defaultLabel}</option>` + services.map((s) => (
      `<option value="${Dharti.esc(s.code)}">${Dharti.esc(s.name_en)}</option>`
    )).join("");
    if (state.serviceCode) {
      serviceSelect.value = state.serviceCode;
    }
  }

  function syncDateControls() {
    const today = todayIso();
    dateInput.min = today;
    if (prevBtn) {
      prevBtn.disabled = state.date <= today;
    }
  }

  function renderTimePills() {
    if (!timePillsEl) return;
    syncDateControls();
    const firstValid = firstBookableHour(state.date);
    if (firstValid !== null && isPastHour(state.date, state.selectedHour)) {
      state.selectedHour = firstValid;
    }
    let html = "";
    for (let h = 6; h <= 19; h++) {
      if (isPastHour(state.date, h)) continue;
      const active = state.selectedHour === h ? " active" : "";
      html += `<button type="button" class="time-pill${active}" data-hour="${h}">${Dharti.esc(fmtHourShort(h))}</button>`;
    }
    if (!html) {
      timePillsEl.innerHTML = `<span class="muted" style="font-size:0.86rem;">No remaining time slots today. Please pick Tomorrow or a later date.</span>`;
      return;
    }
    timePillsEl.innerHTML = html;
    timePillsEl.querySelectorAll("[data-hour]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedHour = Number(btn.dataset.hour);
        renderTimePills();
        if (state.board) {
          if (isStaff) renderStaffView(state.board);
          else renderCustomerView(state.board);
        }
      });
    });
  }

  function opCellClass(free) {
    if (free <= 0) return "op-none";
    if (free <= 2) return "op-low";
    return "op-ok";
  }

  function renderStaffView(board) {
    const services = board.services || [];
    const servicesByCode = {};
    services.forEach((s) => { servicesByCode[s.code] = s; });

    const hour = state.selectedHour;
    const timeStr = `${String(hour).padStart(2, "0")}:00`;
    const hourLabel = fmtHourLong(hour);
    const machines = board.machines || [];

    if (!machines.length) {
      boardArea.innerHTML = `<div class="card empty-state">No machines match the selected filter for ${Dharti.fmtDate(board.date)}.</div>`;
      return;
    }

    // Group machines by category with detailed info for admin/owner, free first inside each group
    const sorted = [...machines].sort((a, b) => {
      const sa = (a.hours || []).find((s) => s.hour === hour);
      const sb = (b.hours || []).find((s) => s.hour === hour);
      const fa = sa && sa.state === "free" ? 0 : (sa && sa.state === "booked" ? 1 : 2);
      const fb = sb && sb.state === "free" ? 0 : (sb && sb.state === "booked" ? 1 : 2);
      if (fa !== fb) return fa - fb;
      return a.unit_code.localeCompare(b.unit_code);
    });

    const freeCount = sorted.filter((m) => {
      const s = (m.hours || []).find((x) => x.hour === hour);
      return s && s.state === "free";
    }).length;
    const bookedCount = sorted.filter((m) => {
      const s = (m.hours || []).find((x) => x.hour === hour);
      return s && s.state === "booked";
    }).length;
    const maintCount = sorted.filter((m) => m.status === "maintenance").length;

    const headingHtml = `
      <div class="flex-between mb-1" style="flex-wrap:wrap;gap:8px;align-items:center;">
        <div>
          <h2 style="margin:0;font-size:1.12rem;color:var(--primary);">
            Available at ${Dharti.esc(hourLabel)} on ${Dharti.fmtDate(board.date)}
          </h2>
          <div class="muted" style="font-size:0.84rem;margin-top:2px;">
            ${freeCount} free &bull; ${bookedCount} booked${maintCount ? ` &bull; ${maintCount} maintenance` : ""} &bull; Showing ${sorted.length} unit(s)
          </div>
        </div>
      </div>
    `;

    const cardsHtml = sorted.map((m) => {
      const svcCode = serviceCodeForCategory(m.category);
      const svc = servicesByCode[svcCode];
      const slot = (m.hours || []).find((s) => s.hour === hour) || { state: "free", label: "Free" };
      const rateText = svc ? `${Dharti.inr(svc.rate)} / ${svc.pricing_unit}` : "Standard rate";
      const isFree = slot.state === "free";
      const isMaint = slot.state === "maintenance";
      const badgeCls = isFree ? "badge-green" : (isMaint ? "badge-slate" : "badge-red");
      const badgeText = isFree ? "Free" : (isMaint ? "Maintenance" : "Booked");
      const bookHref = bookingUrlForStaffCell(m, board.date, timeStr);

      return `
        <div class="avail-machine-card">
          <div>
            <div class="flex-between" style="gap:8px;align-items:center;">
              <span class="badge ${badgeCls}">${badgeText}</span>
              <span class="avail-machine-rate">${Dharti.esc(rateText)}</span>
            </div>
            <h3 class="avail-machine-title">${Dharti.esc(m.name)}</h3>
            <div class="muted" style="font-size:0.82rem;margin-bottom:8px;">
              ${Dharti.esc(Dharti.categoryLabel(m.category))}${svc && svc.name_hi ? ` &bull; <span class="hindi-text">${Dharti.esc(svc.name_hi)}</span>` : ""}
            </div>
            <div class="avail-detail-list">
              <div class="flex-between"><span>Unit Code</span><strong>${Dharti.esc(m.unit_code)}</strong></div>
              <div class="flex-between"><span>Model</span><strong>${Dharti.esc(m.brand_model || "—")}</strong></div>
              <div class="flex-between"><span>Machine Status</span><strong>${Dharti.esc(m.status === "maintenance" ? "Under Maintenance" : "Active")}</strong></div>
              ${m.deposit_amount > 0 ? `<div class="flex-between"><span>Deposit</span><strong>${Dharti.inr(m.deposit_amount)}</strong></div>` : ""}
              ${!isFree ? `<div class="avail-detail-note">${Dharti.esc(slot.label)}</div>` : ""}
            </div>
          </div>
          ${isFree
            ? `<a href="${Dharti.esc(bookHref)}" class="btn btn-primary btn-sm" style="width:100%;">Book ${Dharti.esc(m.unit_code)} for ${Dharti.esc(hourLabel)}</a>`
            : `<button type="button" class="btn btn-outline btn-sm" style="width:100%;" disabled>${isMaint ? "Under Maintenance" : "Booked at " + Dharti.esc(hourLabel)}</button>`
          }
        </div>
      `;
    }).join("");

    boardArea.innerHTML = `
      ${headingHtml}
      <div class="avail-cards-grid">${cardsHtml}</div>
    `;
  }

  function renderCustomerView(board) {
    const services = board.services || [];
    const servicesByCode = {};
    services.forEach((s) => { servicesByCode[s.code] = s; });

    const hour = state.selectedHour;
    const timeStr = `${String(hour).padStart(2, "0")}:00`;
    const hourLabel = fmtHourLong(hour);
    const machines = board.machines || [];

    // Group free units by category at the selected hour (never reveal unit codes/booked times/operators)
    const freeByCat = {};
    machines.forEach((m) => {
      if (m.status !== "active") return;
      const slot = (m.hours || []).find((s) => s.hour === hour);
      if (slot && slot.state === "free") {
        freeByCat[m.category] = (freeByCat[m.category] || 0) + 1;
      }
    });

    const catEntries = Object.entries(freeByCat).sort((a, b) => a[0].localeCompare(b[0]));

    const headingHtml = `
      <div class="mb-1">
        <h2 style="margin:0;font-size:1.12rem;color:var(--primary);">
          Available at ${Dharti.esc(hourLabel)} on ${Dharti.fmtDate(board.date)}
        </h2>
      </div>
    `;

    if (!catEntries.length) {
      boardArea.innerHTML = `
        ${headingHtml}
        <div class="card empty-state">
          No machines are available at ${Dharti.esc(hourLabel)}. Try another time or date.
        </div>
      `;
      return;
    }

    const cardsHtml = catEntries.map(([cat, count]) => {
      const svcCode = serviceCodeForCategory(cat);
      const svc = servicesByCode[svcCode];
      const rateText = svc
        ? `${Dharti.inr(svc.rate)} / ${svc.pricing_unit}`
        : "Standard rate";
      const bookHref = bookingUrlForCustomerCard(svcCode, board.date, timeStr, cat);
      return `
        <div class="avail-machine-card">
          <div>
            <div class="flex-between" style="gap:8px;align-items:center;">
              <span class="badge badge-green">${count} available</span>
              <span class="avail-machine-rate">${Dharti.esc(rateText)}</span>
            </div>
            <h3 class="avail-machine-title">${Dharti.esc(Dharti.categoryLabel(cat))}</h3>
            ${svc && svc.name_hi ? `<div class="muted hindi-text" style="font-size:0.84rem;">${Dharti.esc(svc.name_hi)}</div>` : ""}
          </div>
          <a href="${Dharti.esc(bookHref)}" class="btn btn-primary btn-sm" style="width:100%;">
            Book for ${Dharti.esc(hourLabel)}
          </a>
        </div>
      `;
    }).join("");

    boardArea.innerHTML = `
      ${headingHtml}
      <div class="avail-cards-grid">${cardsHtml}</div>
    `;
  }

  async function fetchBoard({ showLoading = false } = {}) {
    if (state.fetching) return;
    state.fetching = true;
    refreshBtn.disabled = true;
    if (showLoading) {
      boardArea.innerHTML = `<div class="card empty-state">Loading schedule...</div>`;
    }

    const qs = new URLSearchParams();
    qs.set("date", state.date);
    if (state.serviceCode) {
      qs.set("service_code", state.serviceCode);
    }

    try {
      const board = await Dharti.api(`/api/availability?${qs.toString()}`);
      state.board = board;
      populateServiceOptions(board.services);
      updatedLabel.textContent = fmtClockNow();
      if (isStaff) {
        renderStaffView(board);
      } else {
        renderCustomerView(board);
      }
      renderTimePills();
    } catch (err) {
      boardArea.innerHTML = `<div class="alert alert-error">${Dharti.esc(err.message || "Failed to load availability board.")}</div>`;
    } finally {
      state.fetching = false;
      refreshBtn.disabled = false;
    }
  }

  // Event wiring
  dateInput.addEventListener("change", () => {
    if (dateInput.value) {
      const today = todayIso();
      if (dateInput.value < today) {
        state.date = today;
        dateInput.value = today;
        Dharti.toast("Past dates are not available. Showing today.", "error");
      } else {
        state.date = dateInput.value;
      }
      renderTimePills();
      fetchBoard({ showLoading: true });
    }
  });

  prevBtn.addEventListener("click", () => {
    const today = todayIso();
    const prevDate = shiftIsoDate(state.date, -1);
    if (prevDate < today) {
      state.date = today;
    } else {
      state.date = prevDate;
    }
    dateInput.value = state.date;
    renderTimePills();
    fetchBoard({ showLoading: true });
  });

  todayBtn.addEventListener("click", () => {
    state.date = todayIso();
    dateInput.value = state.date;
    renderTimePills();
    fetchBoard({ showLoading: true });
  });

  nextBtn.addEventListener("click", () => {
    state.date = shiftIsoDate(state.date, 1);
    dateInput.value = state.date;
    renderTimePills();
    fetchBoard({ showLoading: true });
  });

  if (serviceSelect) {
    serviceSelect.addEventListener("change", () => {
      state.serviceCode = serviceSelect.value;
      fetchBoard({ showLoading: true });
    });
  }

  refreshBtn.addEventListener("click", () => fetchBoard({ showLoading: false }));

  // Auto-refresh every 30s while visible; pause on hidden tabs
  setInterval(() => {
    if (!document.hidden) {
      fetchBoard({ showLoading: false });
    }
  }, AUTO_REFRESH_MS);

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      fetchBoard({ showLoading: false });
    }
  });

  renderTimePills();
  fetchBoard({ showLoading: true });
})();
