/* Live Schedule:
 * - Customer view: simple Date -> Time -> Available Machines cards (no booked times, no operator counts)
 * - Admin/Owner view: full day timeline board with machines & operators
 */

(function () {
  const dateInput = document.getElementById("avail-date");
  const serviceSelect = document.getElementById("avail-service");
  const boardEl = document.getElementById("avail-board");
  const metaInfo = document.getElementById("avail-meta-info");
  const resultsHeading = document.getElementById("avail-results-heading");
  const timePillGrid = document.getElementById("time-pill-grid");

  const isCustomer = window.USER_ROLE === "customer";
  let selectedHour = 8; // default 8:00 AM for customers
  let lastData = null;

  function todayIso() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function shiftDate(iso, delta) {
    const d = new Date(iso + "T00:00:00");
    d.setDate(d.getDate() + delta);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function formatHourLabel(hour) {
    const suffix = hour >= 12 ? "PM" : "AM";
    const h12 = hour % 12 === 0 ? 12 : hour % 12;
    return `${h12}:00 ${suffix}`;
  }

  function serviceForCategory(cat) {
    if (cat === "tractor") return "tractor_rotavator";
    if (cat === "battery_sprayer" || cat === "water_pump") return "small_tools";
    return cat;
  }

  function rateForCategory(cat) {
    const rates = {
      tractor: "₹1,000 / hour",
      seed_drill: "₹900 / acre",
      combine_harvester: "₹2,000 / acre",
      battery_sprayer: "₹300 / day",
      water_pump: "₹300 / day",
    };
    return rates[cat] || "";
  }

  function renderTimePills() {
    if (!timePillGrid) return;
    const hours = [];
    for (let h = 6; h <= 19; h++) hours.push(h);
    timePillGrid.innerHTML = hours
      .map(
        (h) => `
        <button
          type="button"
          class="time-pill ${h === selectedHour ? "active" : ""}"
          data-hour="${h}"
          aria-pressed="${h === selectedHour ? "true" : "false"}"
        >${formatHourLabel(h)}</button>
      `
      )
      .join("");

    timePillGrid.querySelectorAll(".time-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedHour = Number(btn.dataset.hour);
        timePillGrid.querySelectorAll(".time-pill").forEach((b) => {
          const active = Number(b.dataset.hour) === selectedHour;
          b.classList.toggle("active", active);
          b.setAttribute("aria-pressed", String(active));
        });
        if (lastData) renderCustomerAvailable(lastData);
      });
    });
  }

  function displayNameForCategory(cat) {
    const names = {
      tractor: "Tractor + Rotavator",
      seed_drill: "Seed Drill",
      combine_harvester: "Combine Harvester",
      battery_sprayer: "Battery Sprayer",
      water_pump: "Water Pump",
    };
    return names[cat] || Dharti.categoryLabel(cat);
  }

  function bookingUrlForCategory(cat, dateStr, timeStr) {
    const params = new URLSearchParams({
      service: serviceForCategory(cat),
      date: dateStr,
      time: timeStr,
    });
    if (cat === "battery_sprayer" || cat === "water_pump") {
      params.set("tool_category", cat);
    }
    return `/customer?${params.toString()}`;
  }

  function renderCustomerAvailable(data) {
    const timeStr = `${String(selectedHour).padStart(2, "0")}:00`;
    const timeLabel = formatHourLabel(selectedHour);
    const dateLabel = Dharti.fmtDate(data.date);

    if (resultsHeading) {
      resultsHeading.textContent = `Available at ${timeLabel} on ${dateLabel}`;
    }

    // Group available machines by category (one card per machine type, no unit numbers/models)
    const order = ["tractor", "seed_drill", "combine_harvester", "battery_sprayer", "water_pump"];
    const counts = {};
    data.machines.forEach((m) => {
      const slot = m.hours.find((s) => s.hour === selectedHour);
      if (slot && slot.state === "free") {
        counts[m.category] = (counts[m.category] || 0) + 1;
      }
    });

    const availableCats = order.filter((cat) => counts[cat] > 0);
    metaInfo.textContent = `${availableCats.length} available`;

    if (!availableCats.length) {
      boardEl.innerHTML = `
        <div class="empty-state">
          <strong>No machines are available at ${timeLabel}.</strong>
          <div class="muted mt-1">Please try another time above or pick a different date.</div>
        </div>
      `;
      return;
    }

    const cards = availableCats
      .map((cat) => {
        const title = displayNameForCategory(cat);
        const rate = rateForCategory(cat);
        const count = counts[cat];
        const url = bookingUrlForCategory(cat, data.date, timeStr);
        return `
          <div class="avail-machine-card">
            <div class="flex-between" style="align-items:flex-start;">
              <div>
                <span class="badge badge-green">${count} available</span>
                <h3 class="avail-machine-title">${Dharti.esc(title)}</h3>
              </div>
              <div class="avail-machine-rate">${Dharti.esc(rate)}</div>
            </div>
            <a href="${url}" class="btn btn-primary btn-sm" style="width:100%;">Book for ${timeLabel}</a>
          </div>
        `;
      })
      .join("");

    boardEl.innerHTML = `<div class="avail-cards-grid">${cards}</div>`;
  }

  function renderStaffBoard(data) {
    metaInfo.textContent = `Showing ${data.machines.length} unit(s) • ${data.total_active_operators} active operators`;
    let html = `<table class="avail-table"><thead><tr><th class="machine-col">Machine / Unit</th>`;
    data.hours.forEach((h) => {
      html += `<th>${h.slice(0, 2)}h</th>`;
    });
    html += `</tr></thead><tbody>`;

    // Operator availability row right at the top
    html += `<tr class="op-row"><td class="machine-col">Operators Free<br><span class="field-hint">Out of ${data.total_active_operators} active</span></td>`;
    data.operators_summary.forEach((op) => {
      const cls = op.free === 0 ? "slot-booked" : op.free <= 2 ? "badge-amber" : "slot-free";
      html += `<td class="${cls}" title="${op.free} of ${op.total} operators available at ${op.time}">${op.free}/${op.total}</td>`;
    });
    html += `</tr>`;

    data.machines.forEach((m) => {
      const catLabel = Dharti.categoryLabel(m.category);
      html += `<tr><td class="machine-col"><strong>${Dharti.esc(m.unit_code)}</strong> <span class="muted" style="font-size:0.74rem;">${Dharti.esc(catLabel)}</span><br><span class="field-hint">${Dharti.esc(m.name)}</span></td>`;
      m.hours.forEach((slot) => {
        if (slot.state === "free") {
          const svc = serviceForCategory(m.category);
          html += `<td class="slot-cell slot-free" title="Free at ${slot.time} — Click to book" data-date="${data.date}" data-time="${slot.time}" data-machine="${m.id}" data-service="${svc}" data-category="${m.category}">Free</td>`;
        } else if (slot.state === "maintenance") {
          html += `<td class="slot-cell slot-maintenance" title="${Dharti.esc(slot.label)}">Maint.</td>`;
        } else {
          html += `<td class="slot-cell slot-booked" title="${Dharti.esc(slot.label)}">Booked</td>`;
        }
      });
      html += `</tr>`;
    });

    html += `</tbody></table>`;
    boardEl.innerHTML = html;

    boardEl.querySelectorAll(".slot-free[data-machine]").forEach((cell) => {
      cell.addEventListener("click", () => {
        const params = new URLSearchParams({
          service: cell.dataset.service,
          date: cell.dataset.date,
          time: cell.dataset.time,
          machine_id: cell.dataset.machine,
        });
        if (cell.dataset.category === "battery_sprayer" || cell.dataset.category === "water_pump") {
          params.set("tool_category", cell.dataset.category);
        }
        window.location.href = `/customer?${params.toString()}`;
      });
    });
  }

  async function loadBoard() {
    const d = dateInput.value || todayIso();
    const sc = serviceSelect.value;
    boardEl.innerHTML = `<div class="empty-state">${isCustomer ? "Loading available machines..." : `Loading schedule for ${Dharti.fmtDate(d)}...`}</div>`;
    try {
      const url = `/api/availability?date=${encodeURIComponent(d)}${sc ? `&service_code=${encodeURIComponent(sc)}` : ""}`;
      const data = await Dharti.api(url);
      lastData = data;
      if (isCustomer) {
        renderCustomerAvailable(data);
      } else {
        renderStaffBoard(data);
      }
    } catch (err) {
      boardEl.innerHTML = `<div class="empty-state" style="color:var(--red);">${Dharti.esc(err.message)}</div>`;
    }
  }

  dateInput.value = todayIso();
  if (isCustomer) renderTimePills();
  dateInput.addEventListener("change", loadBoard);
  serviceSelect.addEventListener("change", loadBoard);
  document.getElementById("btn-prev-day").addEventListener("click", () => {
    dateInput.value = shiftDate(dateInput.value || todayIso(), -1);
    loadBoard();
  });
  document.getElementById("btn-next-day").addEventListener("click", () => {
    dateInput.value = shiftDate(dateInput.value || todayIso(), 1);
    loadBoard();
  });
  document.getElementById("btn-today").addEventListener("click", () => {
    dateInput.value = todayIso();
    loadBoard();
  });

  loadBoard();
})();
