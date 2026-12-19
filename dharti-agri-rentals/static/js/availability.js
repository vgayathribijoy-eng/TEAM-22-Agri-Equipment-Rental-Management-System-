/* Live Availability Timeline Board (machines + 10 operators) */

(function () {
  const dateInput = document.getElementById("avail-date");
  const serviceSelect = document.getElementById("avail-service");
  const boardEl = document.getElementById("avail-board");
  const metaInfo = document.getElementById("avail-meta-info");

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

  function serviceForCategory(cat) {
    if (cat === "tractor") return "tractor_rotavator";
    if (cat === "battery_sprayer" || cat === "water_pump") return "small_tools";
    return cat;
  }

  async function loadBoard() {
    const d = dateInput.value || todayIso();
    const sc = serviceSelect.value;
    boardEl.innerHTML = `<div class="empty-state">Loading schedule for ${Dharti.fmtDate(d)}...</div>`;
    try {
      const url = `/api/availability?date=${encodeURIComponent(d)}${sc ? `&service_code=${encodeURIComponent(sc)}` : ""}`;
      const data = await Dharti.api(url);
      renderBoard(data);
    } catch (err) {
      boardEl.innerHTML = `<div class="empty-state" style="color:var(--red);">${Dharti.esc(err.message)}</div>`;
    }
  }

  function renderBoard(data) {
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

  dateInput.value = todayIso();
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
