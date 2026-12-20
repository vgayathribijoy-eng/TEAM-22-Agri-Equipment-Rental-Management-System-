/* Admin Console JS: full access to bookings, fleet, 10 operators, expenses, farmers/dues, villages, SMS log */

(function () {
  Dharti.initTabs();

  const state = {
    meta: null,
    machines: [],
    operators: [],
    timeSlots: [],
    blockedSlots: [],
    bookingsById: {},
  };

  async function refreshAll() {
    await Promise.all([
      loadBookings(),
      loadFleet(),
      loadOperators(),
      loadTimeSlots(),
      loadExpenses(),
      loadFarmers(),
      loadVillages(),
    ]);
  }

  async function loadBookings() {
    const params = new URLSearchParams();
    const q = document.getElementById("f-q").value.trim();
    const d = document.getElementById("f-date").value;
    const s = document.getElementById("f-status").value;
    const p = document.getElementById("f-pay").value;
    if (q) params.set("q", q);
    if (d) params.set("date", d);
    if (s) params.set("status", s);
    if (p) params.set("payment_status", p);

    const data = await Dharti.api(`/api/bookings?${params.toString()}`);
    const wrap = document.getElementById("adm-bookings-wrap");
    if (!q && !d && !s && !p && state.meta) {
      const todayCount = data.bookings.filter((b) => b.booking_date === state.meta.today && b.status !== "cancelled").length;
      document.getElementById("ak-today").textContent = todayCount;
    }

    if (!data.bookings.length) {
      wrap.innerHTML = `<div class="empty-state">No bookings match your filters.</div>`;
      return;
    }

    state.bookingsById = {};
    data.bookings.forEach((b) => { state.bookingsById[b.id] = b; });
    Dharti.paginateTable(wrap, data.bookings, (rows) => `<table>
      <thead><tr>
        <th>Code</th><th>Farmer &amp; Village</th><th>Date &amp; Slot</th><th>Machine &amp; Operator</th>
        <th>Crop / Qty</th><th class="num">Total</th><th class="num">Due</th><th>Payment</th><th>Status</th><th>Actions</th>
      </tr></thead>
      <tbody>
        ${rows.map((b) => `<tr>
          <td><strong>${Dharti.esc(b.booking_code)}</strong></td>
          <td><strong>${Dharti.esc(b.farmer_name)}</strong><br><span class="field-hint">${Dharti.esc(b.farmer_phone)} • ${Dharti.esc(b.village_name)}</span></td>
          <td>${Dharti.fmtDate(b.booking_date)}<br><span class="field-hint">${b.billing_unit === "day" ? `to ${Dharti.fmtDate(b.end_date)}` : `${b.start_time}–${b.end_time}`}</span></td>
          <td>${Dharti.esc(b.unit_code)}${b.coupled_tractor_code ? ` + ${Dharti.esc(b.coupled_tractor_code)}` : ""}<br><span class="field-hint">${Dharti.esc(b.operator_name || "No operator")}</span></td>
          <td>${Dharti.esc(b.crop)}<br><span class="field-hint">${b.quantity} ${b.billing_unit}(s) • ${b.land_acres} ac</span></td>
          <td class="num"><strong>${Dharti.inr(b.total_amount)}</strong></td>
          <td class="num" style="color:${b.due_amount > 0 ? "var(--red)" : "var(--green)"};font-weight:700;">${Dharti.inr(b.due_amount)}</td>
          <td>${b.payment_method}<br>${Dharti.statusBadge(b.payment_status)}</td>
          <td>${Dharti.statusBadge(b.status)}</td>
          <td>
            <div class="flex gap-1" style="flex-wrap:wrap;">
              <button class="btn btn-outline btn-sm" onclick="openEditBooking(${b.id})">Edit</button>
              ${b.status !== "cancelled" && b.due_amount > 0 ? `<button class="btn btn-accent btn-sm" onclick="openAdmPay(${b.id})">Pay</button>` : ""}
              ${b.status !== "cancelled" && b.due_amount > 0 ? `<button class="btn btn-ghost btn-sm" onclick="sendReminder(${b.customer_id})" title="Send Reminder">Remind</button>` : ""}
              <a href="/bill/${b.customer_id}" target="_blank" class="btn btn-ghost btn-sm">Bill</a>
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.openAdmPay = function (bookingId) {
    const b = state.bookingsById[bookingId];
    if (!b) return;
    document.getElementById("ap-booking-id").value = b.id;
    document.getElementById("ap-info").textContent = `${b.booking_code} — ${b.farmer_name} (${b.village_name}) • Balance Due: ${Dharti.inr(b.due_amount)}`;
    document.getElementById("ap-amount").value = b.due_amount;
    document.getElementById("ap-amount").max = b.due_amount;
    document.getElementById("ap-method").value = b.payment_method || "COD";
    document.getElementById("ap-ref").value = "";
    Dharti.openModal("adm-pay-modal");
  };

  window.openEditBooking = function (bookingId) {
    const b = state.bookingsById[bookingId];
    if (!b) return;
    document.getElementById("ae-id").value = b.id;
    document.getElementById("ae-info").textContent = `${b.booking_code} • ${b.service_name_en} (${b.unit_code}) on ${Dharti.fmtDate(b.booking_date)} ${b.start_time}–${b.end_time}`;
    document.getElementById("ae-status").value = b.status;
    document.getElementById("ae-qty").value = b.quantity;
    document.getElementById("ae-notes").value = b.field_notes || "";
    const opSel = document.getElementById("ae-operator");
    opSel.innerHTML = `<option value="">No operator</option>` + state.operators.map((op) =>
      `<option value="${op.id}" ${b.operator_id === op.id ? "selected" : ""}>${Dharti.esc(op.code)} — ${Dharti.esc(op.name)} (${Dharti.esc(op.status)})</option>`
    ).join("");
    Dharti.openModal("adm-edit-modal");
  };

  async function loadFleet() {
    const data = await Dharti.api("/api/machines");
    state.machines = data.machines;
    document.getElementById("ak-fleet").textContent = data.machines.length;

    const eSel = document.getElementById("e-machine");
    eSel.innerHTML = data.machines.map((m) =>
      `<option value="${m.id}">${Dharti.esc(m.unit_code)} — ${Dharti.esc(m.name)}</option>`
    ).join("");

    const mOptionsAll = `<option value="">All Machines (Global)</option>` + data.machines.map((m) =>
      `<option value="${m.id}">${Dharti.esc(m.unit_code)} — ${Dharti.esc(m.name)}</option>`
    ).join("");
    const mOptionsNone = `<option value="">None (Unassigned)</option>` + data.machines.map((m) =>
      `<option value="${m.id}">${Dharti.esc(m.unit_code)} — ${Dharti.esc(m.name)}</option>`
    ).join("");
    ["bs-machine", "ts-machine"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = mOptionsAll;
    });
    const wmM = document.getElementById("wm-machine");
    if (wmM) wmM.innerHTML = mOptionsNone;

    Dharti.paginateTable(document.getElementById("adm-fleet-wrap"), data.machines, (rows) => `<table>
      <thead><tr><th>Code</th><th>Machine / Tool</th><th>Category</th><th>Rental Price</th><th>Assigned Worker</th><th class="num">Jobs Today</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>
        ${rows.map((m) => `<tr>
          <td><strong>${Dharti.esc(m.unit_code)}</strong></td>
          <td>${Dharti.esc(m.name)}<br><span class="field-hint">${Dharti.esc(m.brand_model || "")} ${m.notes ? `• ${Dharti.esc(m.notes)}` : ""}</span></td>
          <td>${Dharti.esc(Dharti.categoryLabel(m.category))}</td>
          <td>${m.rental_price > 0 ? `<strong>${Dharti.inr(m.rental_price)}</strong>` : `<span class="field-hint">Category rate</span>`}${m.deposit_amount > 0 ? `<br><span class="field-hint">Dep: ${Dharti.inr(m.deposit_amount)}</span>` : ""}</td>
          <td>${m.assigned_operator_name ? `<strong>${Dharti.esc(m.assigned_operator_name)}</strong><br><span class="field-hint">${Dharti.esc(m.assigned_operator_code)}</span>` : `<span class="field-hint">Unassigned</span>`}</td>
          <td class="num">${m.jobs_today}</td>
          <td>${Dharti.statusBadge(m.status)}</td>
          <td>
            <div class="flex gap-1" style="flex-wrap:wrap;">
              <button class="btn btn-outline btn-sm" onclick="openEditMachine(${m.id})">Edit</button>
              <button class="btn btn-outline btn-sm" onclick="toggleMachineStatus(${m.id}, '${m.status === "active" ? "maintenance" : "active"}')">
                ${m.status === "active" ? "Maintenance" : "Activate"}
              </button>
              <button class="btn btn-danger btn-sm" onclick="deleteMachine(${m.id}, '${Dharti.esc(m.unit_code)}')">Delete</button>
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.openEditMachine = function (id) {
    const m = state.machines.find((x) => x.id === id);
    if (!m) return;
    document.getElementById("em-id").value = m.id;
    document.getElementById("em-title").textContent = `Edit Machine ${m.unit_code}`;
    document.getElementById("em-name").value = m.name || "";
    document.getElementById("em-cat").value = m.category || "";
    document.getElementById("em-model").value = m.brand_model || "";
    document.getElementById("em-price").value = m.rental_price || 0;
    document.getElementById("em-dep").value = m.deposit_amount || 0;
    document.getElementById("em-status").value = m.status || "active";
    document.getElementById("em-worker").value = m.assigned_operator_id || "";
    document.getElementById("em-notes").value = m.notes || "";
    Dharti.openModal("edit-machine-modal");
  };

  window.deleteMachine = async function (id, code) {
    if (!confirm(`Are you sure you want to delete machine ${code}?`)) return;
    try {
      const res = await Dharti.api(`/api/machines/${id}`, { method: "DELETE" });
      Dharti.toast(res.message || "Machine deleted.", "success");
      await loadFleet();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  window.toggleMachineStatus = async function (id, newStatus) {
    try {
      await Dharti.api(`/api/machines/${id}`, { method: "PATCH", body: { status: newStatus } });
      Dharti.toast(`Machine marked ${newStatus}.`, "success");
      await loadFleet();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadOperators() {
    const d = document.getElementById("op-date").value || (state.meta && state.meta.today) || "";
    const data = await Dharti.api(`/api/operators?date=${encodeURIComponent(d)}`);
    state.operators = data.operators;
    const activeCount = data.operators.filter((o) => o.status === "active").length;
    document.getElementById("ak-ops").textContent = `${activeCount}/${data.operators.length}`;

    const opOptions = `<option value="">None (Unassigned)</option>` + data.operators.map((op) =>
      `<option value="${op.id}">${Dharti.esc(op.code)} — ${Dharti.esc(op.name)}</option>`
    ).join("");
    ["nm-worker", "em-worker"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = opOptions;
    });

    Dharti.paginateTable(document.getElementById("adm-ops-wrap"), data.operators, (rows) => `<table>
      <thead><tr><th>Worker ID</th><th>Worker Details</th><th>Phone &amp; Address</th><th>Assigned Machine(s)</th><th>Availability (${Dharti.fmtDate(data.date)})</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>
        ${rows.map((op) => `<tr>
          <td><strong>${Dharti.esc(op.code)}</strong></td>
          <td><strong>${Dharti.esc(op.name)}</strong><br><span class="field-hint">${Dharti.esc(op.skills)} • Wage ${Dharti.inr(op.daily_wage)}</span></td>
          <td>${Dharti.esc(op.phone)}<br><span class="field-hint">${Dharti.esc(op.address || op.village_name || "—")}</span></td>
          <td>${op.assigned_machines && op.assigned_machines.length
            ? op.assigned_machines.map((m) => `<span class="badge badge-blue">${Dharti.esc(m.unit_code)}</span>`).join(" ")
            : `<span class="field-hint">Unassigned</span>`}</td>
          <td>${op.jobs_on_date.length
            ? op.jobs_on_date.map((j) => `<div style="font-size:0.8rem;"><strong>${j.start_time}–${j.end_time}</strong> ${Dharti.esc(j.unit_code)} (${Dharti.esc(j.village_name)})</div>`).join("")
            : `<span class="badge badge-green">Available (${op.shift_start}–${op.shift_end})</span>`}</td>
          <td>${Dharti.statusBadge(op.status)}</td>
          <td>
            <div class="flex gap-1" style="flex-wrap:wrap;">
              <button class="btn btn-outline btn-sm" onclick="openEditWorker(${op.id})">Edit</button>
              <button class="btn btn-outline btn-sm" onclick="toggleOpStatus(${op.id}, '${op.status === "active" ? "inactive" : "active"}')">
                ${op.status === "active" ? "Deactivate" : "Activate"}
              </button>
              <button class="btn btn-danger btn-sm" onclick="deleteWorker(${op.id}, '${Dharti.esc(op.code)}')">Delete</button>
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.openEditWorker = function (id) {
    const op = state.operators.find((x) => x.id === id);
    if (!op) return;
    document.getElementById("wm-id").value = op.id;
    document.getElementById("wm-title").textContent = `Edit Worker ${op.code}`;
    document.getElementById("wm-code").value = op.code || "";
    document.getElementById("wm-code").disabled = true;
    document.getElementById("wm-name").value = op.name || "";
    document.getElementById("wm-phone").value = op.phone || "";
    document.getElementById("wm-status").value = op.status || "active";
    document.getElementById("wm-address").value = op.address || "";
    document.getElementById("wm-wage").value = op.daily_wage || 600;
    document.getElementById("wm-skills").value = op.skills || "";
    document.getElementById("wm-machine").value = (op.assigned_machines && op.assigned_machines[0]) ? op.assigned_machines[0].id : "";
    Dharti.openModal("worker-modal");
  };

  window.deleteWorker = async function (id, code) {
    if (!confirm(`Are you sure you want to delete worker ${code}?`)) return;
    try {
      const res = await Dharti.api(`/api/operators/${id}`, { method: "DELETE" });
      Dharti.toast(res.message || "Worker deleted.", "success");
      await Promise.all([loadOperators(), loadFleet()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadTimeSlots() {
    const data = await Dharti.api("/api/timeslots");
    state.timeSlots = data.time_slots || [];
    state.blockedSlots = data.blocked_slots || [];

    const slotsWrap = document.getElementById("adm-slots-wrap");
    if (!state.timeSlots.length) {
      slotsWrap.innerHTML = `<div class="empty-state">No time slots configured.</div>`;
    } else {
      slotsWrap.innerHTML = `<table>
        <thead><tr><th>Label</th><th>Hours</th><th>Machine</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>
          ${state.timeSlots.map((s) => `<tr>
            <td><strong>${Dharti.esc(s.label)}</strong></td>
            <td>${s.start_time} – ${s.end_time}</td>
            <td>${s.unit_code ? Dharti.esc(s.unit_code) : `<span class="field-hint">All Machines</span>`}</td>
            <td>${s.is_enabled ? `<span class="badge badge-green">Enabled</span>` : `<span class="badge badge-slate">Disabled</span>`}</td>
            <td>
              <div class="flex gap-1">
                <button class="btn btn-outline btn-sm" onclick="openEditSlot(${s.id})">Edit</button>
                <button class="btn btn-outline btn-sm" onclick="toggleSlot(${s.id}, ${s.is_enabled ? 0 : 1})">${s.is_enabled ? "Disable" : "Enable"}</button>
                <button class="btn btn-danger btn-sm" onclick="deleteSlot(${s.id})">Delete</button>
              </div>
            </td>
          </tr>`).join("")}
        </tbody>
      </table>`;
    }

    const blkWrap = document.getElementById("adm-blocked-wrap");
    if (!state.blockedSlots.length) {
      blkWrap.innerHTML = `<div class="empty-state">No blocked dates or slots.</div>`;
    } else {
      blkWrap.innerHTML = `<table>
        <thead><tr><th>Date &amp; Time</th><th>Machine</th><th>Reason</th><th></th></tr></thead>
        <tbody>
          ${state.blockedSlots.map((b) => `<tr>
            <td><strong>${Dharti.fmtDate(b.block_date)}</strong><br><span class="field-hint">${b.start_time}–${b.end_time}</span></td>
            <td>${b.unit_code ? Dharti.esc(b.unit_code) : "All"}</td>
            <td>${Dharti.esc(b.reason || "—")}</td>
            <td><button class="btn btn-danger btn-sm" onclick="deleteBlockedSlot(${b.id})">Unblock</button></td>
          </tr>`).join("")}
        </tbody>
      </table>`;
    }
  }

  window.openEditSlot = function (id) {
    const s = state.timeSlots.find((x) => x.id === id);
    if (!s) return;
    document.getElementById("ts-id").value = s.id;
    document.getElementById("ts-title").textContent = "Edit Time Slot";
    document.getElementById("ts-label").value = s.label;
    document.getElementById("ts-start").value = s.start_time;
    document.getElementById("ts-end").value = s.end_time;
    document.getElementById("ts-machine").value = s.machine_id || "";
    document.getElementById("ts-enabled").value = s.is_enabled ? "1" : "0";
    Dharti.openModal("timeslot-modal");
  };

  window.toggleSlot = async function (id, enabled) {
    await Dharti.api(`/api/timeslots/${id}`, { method: "PATCH", body: { is_enabled: Boolean(enabled) } });
    Dharti.toast(`Time slot ${enabled ? "enabled" : "disabled"}.`, "success");
    await loadTimeSlots();
  };

  window.deleteSlot = async function (id) {
    if (!confirm("Delete this booking time slot?")) return;
    await Dharti.api(`/api/timeslots/${id}`, { method: "DELETE" });
    Dharti.toast("Time slot deleted.", "success");
    await loadTimeSlots();
  };

  window.deleteBlockedSlot = async function (id) {
    if (!confirm("Remove this blocked date/slot?")) return;
    await Dharti.api(`/api/blocked-slots/${id}`, { method: "DELETE" });
    Dharti.toast("Slot unblocked.", "success");
    await loadTimeSlots();
  };

  window.toggleOpStatus = async function (id, newStatus) {
    try {
      await Dharti.api(`/api/operators/${id}`, { method: "PATCH", body: { status: newStatus } });
      Dharti.toast(`Operator status updated to ${newStatus}.`, "success");
      await loadOperators();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadExpenses() {
    const data = await Dharti.api("/api/expenses");
    const wrap = document.getElementById("adm-expenses-wrap");
    if (!data.expenses.length) {
      wrap.innerHTML = `<div class="empty-state">No running costs recorded yet.</div>`;
      return;
    }
    Dharti.paginateTable(wrap, data.expenses, (rows) => `<table>
      <thead><tr><th>Date</th><th>Machine</th><th>Category</th><th>Description</th><th class="num">Amount</th><th></th></tr></thead>
      <tbody>
        ${rows.map((e) => `<tr>
          <td>${Dharti.fmtDate(e.expense_date)}</td>
          <td><strong>${Dharti.esc(e.unit_code || "General")}</strong></td>
          <td><span class="badge badge-slate">${Dharti.esc(Dharti.expenseLabel(e.category))}</span></td>
          <td>${Dharti.esc(e.description)}</td>
          <td class="num"><strong>${Dharti.inr(e.amount)}</strong></td>
          <td><button class="btn btn-ghost btn-sm" onclick="deleteExpense(${e.id})" style="color:var(--red);">Delete</button></td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.deleteExpense = async function (id) {
    if (!confirm("Delete this expense entry?")) return;
    await Dharti.api(`/api/expenses/${id}`, { method: "DELETE" });
    Dharti.toast("Expense deleted.", "success");
    await loadExpenses();
  };

  async function loadFarmers() {
    const data = await Dharti.api("/api/customers");
    const totalDues = data.customers.reduce((acc, c) => acc + Number(c.balance_due || 0), 0);
    document.getElementById("ak-dues").textContent = Dharti.inr(totalDues);

    Dharti.paginateTable(document.getElementById("adm-farmers-wrap"), data.customers, (rows) => `<table>
      <thead><tr><th>Farmer</th><th>Phone</th><th>Village</th><th class="num">Jobs</th><th class="num">Billed</th><th class="num">Paid</th><th class="num">Balance Due</th><th class="num">Reminders</th><th>Actions</th></tr></thead>
      <tbody>
        ${rows.map((c) => `<tr>
          <td><strong>${Dharti.esc(c.name)}</strong></td>
          <td>${Dharti.esc(c.phone)}</td>
          <td>${Dharti.esc(c.village_name || "—")}</td>
          <td class="num">${c.job_count}</td>
          <td class="num">${Dharti.inr(c.total_billed)}</td>
          <td class="num">${Dharti.inr(c.total_paid)}</td>
          <td class="num" style="color:${c.balance_due > 0 ? "var(--red)" : "var(--green)"};font-weight:700;">${Dharti.inr(c.balance_due)}</td>
          <td class="num">${c.reminders_sent || 0}</td>
          <td>
            <div class="flex gap-1">
              <a href="/bill/${c.id}" target="_blank" class="btn btn-outline btn-sm">Clear Bill</a>
              ${c.balance_due > 0 ? `<button class="btn btn-accent btn-sm" onclick="sendReminder(${c.id})">Remind</button>` : `<span class="badge badge-green">Settled</span>`}
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.sendReminder = async function (customerId) {
    try {
      const res = await Dharti.api("/api/reminders/send", { method: "POST", body: { customer_id: customerId } });
      Dharti.toast(res.message || "Reminder sent!", "success");
      await Promise.all([loadFarmers(), loadBookings()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadVillages() {
    const data = await Dharti.api("/api/villages");
    Dharti.paginateTable(document.getElementById("adm-villages-wrap"), data.villages, (rows, startIdx) => `<table>
      <thead><tr><th>#</th><th>Village</th><th>Tehsil</th><th class="num">Distance</th><th class="num">Registered</th><th class="num">Jobs</th><th class="num">Billed</th><th class="num">Amount Owed</th></tr></thead>
      <tbody id="adm-villages-body">
        ${rows.map((v, i) => `<tr>
          <td>${startIdx + i + 1}</td>
          <td><strong>${Dharti.esc(v.name)}</strong></td>
          <td>${Dharti.esc(v.tehsil)}</td>
          <td class="num">${v.distance_km} km</td>
          <td class="num">${v.registered_customers}</td>
          <td class="num">${v.total_jobs}</td>
          <td class="num">${Dharti.inr(v.total_billed)}</td>
          <td class="num" style="color:${v.balance_due > 0 ? "var(--red)" : "var(--text-muted)"};font-weight:${v.balance_due > 0 ? "700" : "400"};">${Dharti.inr(v.balance_due)}</td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  // Event bindings
  document.getElementById("btn-filter-bookings").addEventListener("click", loadBookings);
  document.getElementById("btn-reset-bookings").addEventListener("click", () => {
    ["f-q", "f-date", "f-status", "f-pay"].forEach((id) => (document.getElementById(id).value = ""));
    loadBookings();
  });
  document.getElementById("op-date").addEventListener("change", loadOperators);

  document.getElementById("adm-pay-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const bid = document.getElementById("ap-booking-id").value;
    try {
      const res = await Dharti.api(`/api/bookings/${bid}/pay`, {
        method: "POST",
        body: {
          amount: Number(document.getElementById("ap-amount").value),
          method: document.getElementById("ap-method").value,
          reference: document.getElementById("ap-ref").value.trim(),
        },
      });
      Dharti.closeModal("adm-pay-modal");
      Dharti.toast("Payment recorded.", "success");
      await Promise.all([loadBookings(), loadFarmers()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("adm-edit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const bid = document.getElementById("ae-id").value;
    try {
      await Dharti.api(`/api/bookings/${bid}`, {
        method: "PATCH",
        body: {
          status: document.getElementById("ae-status").value,
          operator_id: document.getElementById("ae-operator").value ? Number(document.getElementById("ae-operator").value) : null,
          quantity: Number(document.getElementById("ae-qty").value),
          field_notes: document.getElementById("ae-notes").value.trim(),
        },
      });
      Dharti.closeModal("adm-edit-modal");
      Dharti.toast("Booking updated.", "success");
      await Promise.all([loadBookings(), loadOperators(), loadFarmers()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("expense-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await Dharti.api("/api/expenses", {
        method: "POST",
        body: {
          machine_id: Number(document.getElementById("e-machine").value),
          expense_date: document.getElementById("e-date").value,
          category: document.getElementById("e-cat").value,
          amount: Number(document.getElementById("e-amount").value),
          description: document.getElementById("e-desc").value.trim(),
        },
      });
      document.getElementById("e-amount").value = "";
      document.getElementById("e-desc").value = "";
      Dharti.toast("Running cost recorded.", "success");
      await loadExpenses();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("nm-cat").addEventListener("change", (e) => {
    const isCustom = e.target.value === "__custom__";
    document.getElementById("nm-custom-cat-group").style.display = isCustom ? "flex" : "none";
    document.getElementById("nm-custom-cat").required = isCustom;
  });

  document.getElementById("add-machine-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const selCat = document.getElementById("nm-cat").value;
    const category = selCat === "__custom__"
      ? document.getElementById("nm-custom-cat").value.trim()
      : selCat;
    try {
      const res = await Dharti.api("/api/machines", {
        method: "POST",
        body: {
          unit_code: document.getElementById("nm-code").value.trim(),
          category: category,
          name: document.getElementById("nm-name").value.trim(),
          brand_model: document.getElementById("nm-model").value.trim(),
          deposit_amount: Number(document.getElementById("nm-dep").value || 0),
          rental_price: Number(document.getElementById("nm-price").value || 0),
          assigned_operator_id: document.getElementById("nm-worker").value || null,
          notes: document.getElementById("nm-notes").value.trim(),
          quantity: Number(document.getElementById("nm-qty").value || 1),
        },
      });
      Dharti.closeModal("add-machine-modal");
      document.getElementById("add-machine-form").reset();
      document.getElementById("nm-custom-cat-group").style.display = "none";
      Dharti.toast(`Added ${res.count || 1} machine(s) to fleet.`, "success");
      await Promise.all([loadFleet(), loadOperators()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("edit-machine-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("em-id").value;
    try {
      await Dharti.api(`/api/machines/${id}`, {
        method: "PATCH",
        body: {
          name: document.getElementById("em-name").value.trim(),
          category: document.getElementById("em-cat").value.trim(),
          brand_model: document.getElementById("em-model").value.trim(),
          rental_price: Number(document.getElementById("em-price").value || 0),
          deposit_amount: Number(document.getElementById("em-dep").value || 0),
          status: document.getElementById("em-status").value,
          assigned_operator_id: document.getElementById("em-worker").value || null,
          notes: document.getElementById("em-notes").value.trim(),
        },
      });
      Dharti.closeModal("edit-machine-modal");
      Dharti.toast("Machine updated.", "success");
      await Promise.all([loadFleet(), loadOperators()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("btn-open-add-worker").addEventListener("click", () => {
    document.getElementById("worker-form").reset();
    document.getElementById("wm-id").value = "";
    document.getElementById("wm-code").disabled = false;
    document.getElementById("wm-title").textContent = "Add New Worker";
    Dharti.openModal("worker-modal");
  });

  document.getElementById("worker-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("wm-id").value;
    const payload = {
      code: document.getElementById("wm-code").value.trim(),
      name: document.getElementById("wm-name").value.trim(),
      phone: document.getElementById("wm-phone").value.trim(),
      status: document.getElementById("wm-status").value,
      address: document.getElementById("wm-address").value.trim(),
      assigned_machine_id: document.getElementById("wm-machine").value || null,
      daily_wage: Number(document.getElementById("wm-wage").value || 600),
      skills: document.getElementById("wm-skills").value.trim(),
      password: document.getElementById("wm-password").value.trim(),
    };
    try {
      const res = await Dharti.api(id ? `/api/operators/${id}` : "/api/operators", {
        method: id ? "PATCH" : "POST",
        body: payload,
      });
      Dharti.closeModal("worker-modal");
      Dharti.toast(res.message || "Worker saved.", "success");
      await Promise.all([loadOperators(), loadFleet()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("btn-open-add-slot").addEventListener("click", () => {
    document.getElementById("timeslot-form").reset();
    document.getElementById("ts-id").value = "";
    document.getElementById("ts-title").textContent = "Add Time Slot";
    Dharti.openModal("timeslot-modal");
  });

  document.getElementById("timeslot-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("ts-id").value;
    const payload = {
      label: document.getElementById("ts-label").value.trim(),
      start_time: document.getElementById("ts-start").value,
      end_time: document.getElementById("ts-end").value,
      machine_id: document.getElementById("ts-machine").value || null,
      is_enabled: document.getElementById("ts-enabled").value === "1",
    };
    try {
      const res = await Dharti.api(id ? `/api/timeslots/${id}` : "/api/timeslots", {
        method: id ? "PATCH" : "POST",
        body: payload,
      });
      Dharti.closeModal("timeslot-modal");
      Dharti.toast(res.message || "Time slot saved.", "success");
      await loadTimeSlots();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("block-slot-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await Dharti.api("/api/blocked-slots", {
        method: "POST",
        body: {
          machine_id: document.getElementById("bs-machine").value || null,
          block_date: document.getElementById("bs-date").value,
          start_time: document.getElementById("bs-start").value,
          end_time: document.getElementById("bs-end").value,
          reason: document.getElementById("bs-reason").value.trim(),
        },
      });
      Dharti.toast(res.message || "Slot blocked.", "success");
      document.getElementById("bs-reason").value = "";
      await loadTimeSlots();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("btn-remind-all").addEventListener("click", async () => {
    if (!confirm("Send a payment reminder to ALL farmers with pending dues?")) return;
    try {
      const res = await Dharti.api("/api/reminders/send", { method: "POST", body: {} });
      Dharti.toast(res.message, "success");
      await Promise.all([loadFarmers(), loadBookings()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  async function init() {
    state.meta = await Dharti.api("/api/meta");
    document.getElementById("op-date").value = state.meta.today;
    document.getElementById("e-date").value = state.meta.today;
    document.getElementById("bs-date").value = state.meta.today;
    await refreshAll();
  }

  init().catch((err) => Dharti.toast(err.message, "error"));
})();
