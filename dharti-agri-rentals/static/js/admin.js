/* Admin Console JS: full access to bookings, fleet, 10 operators, expenses, farmers/dues, villages, SMS log */

(function () {
  Dharti.initTabs();

  const state = {
    meta: null,
    machines: [],
    operators: [],
    bookingsById: {},
  };

  async function refreshAll() {
    await Promise.all([
      loadBookings(),
      loadFleet(),
      loadOperators(),
      loadExpenses(),
      loadFarmers(),
      loadVillages(),
      loadSms(),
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
    wrap.innerHTML = `<table>
      <thead><tr>
        <th>Code</th><th>Farmer &amp; Village</th><th>Date &amp; Slot</th><th>Machine &amp; Operator</th>
        <th>Crop / Qty</th><th class="num">Total</th><th class="num">Due</th><th>Payment</th><th>Status</th><th>Actions</th>
      </tr></thead>
      <tbody>
        ${data.bookings.map((b) => `<tr>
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
              ${b.status !== "cancelled" && b.due_amount > 0 ? `<button class="btn btn-ghost btn-sm" onclick="sendReminder(${b.customer_id})" title="Send Hindi Reminder">Remind</button>` : ""}
              <a href="/bill/${b.customer_id}" target="_blank" class="btn btn-ghost btn-sm">Bill</a>
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`;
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

    document.getElementById("adm-fleet-wrap").innerHTML = `<table>
      <thead><tr><th>Code</th><th>Machine / Tool</th><th>Category</th><th>Model</th><th class="num">Deposit</th><th class="num">Jobs Today</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>
        ${data.machines.map((m) => `<tr>
          <td><strong>${Dharti.esc(m.unit_code)}</strong></td>
          <td>${Dharti.esc(m.name)}<br><span class="field-hint">${Dharti.esc(m.notes || "")}</span></td>
          <td>${Dharti.esc(Dharti.categoryLabel(m.category))}</td>
          <td>${Dharti.esc(m.brand_model)}</td>
          <td class="num">${m.deposit_amount > 0 ? Dharti.inr(m.deposit_amount) : "—"}</td>
          <td class="num">${m.jobs_today}</td>
          <td>${Dharti.statusBadge(m.status)}</td>
          <td>
            <button class="btn btn-outline btn-sm" onclick="toggleMachineStatus(${m.id}, '${m.status === "active" ? "maintenance" : "active"}')">
              ${m.status === "active" ? "Mark Maintenance" : "Mark Active"}
            </button>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  }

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

    document.getElementById("adm-ops-wrap").innerHTML = `<table>
      <thead><tr><th>Code</th><th>Operator</th><th>Phone</th><th>Skills</th><th>Shift</th><th class="num">Hrs Booked</th><th>Assigned Jobs (${Dharti.fmtDate(data.date)})</th><th>Status</th><th>Action</th></tr></thead>
      <tbody>
        ${data.operators.map((op) => `<tr>
          <td><strong>${Dharti.esc(op.code)}</strong></td>
          <td><strong>${Dharti.esc(op.name)}</strong><br><span class="field-hint">${Dharti.esc(op.village_name || "")} • Wage ${Dharti.inr(op.daily_wage)}</span></td>
          <td>${Dharti.esc(op.phone)}</td>
          <td style="font-size:0.78rem;">${Dharti.esc(op.skills)}</td>
          <td>${op.shift_start}–${op.shift_end}</td>
          <td class="num"><strong>${op.booked_hours}h</strong></td>
          <td>${op.jobs_on_date.length
            ? op.jobs_on_date.map((j) => `<div style="font-size:0.8rem;"><strong>${j.start_time}–${j.end_time}</strong> ${Dharti.esc(j.unit_code)} (${Dharti.esc(j.village_name)})</div>`).join("")
            : `<span class="badge badge-green">Completely Free</span>`}</td>
          <td>${Dharti.statusBadge(op.status)}</td>
          <td>
            <button class="btn btn-outline btn-sm" onclick="toggleOpStatus(${op.id}, '${op.status === "active" ? "on_leave" : "active"}')">
              ${op.status === "active" ? "Set Leave" : "Set Active"}
            </button>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  }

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
    state.bookingsById = {};
    data.bookings.forEach((b) => { state.bookingsById[b.id] = b; });
    wrap.innerHTML = `<table>
      <thead><tr><th>Date</th><th>Machine</th><th>Category</th><th>Description</th><th class="num">Amount</th><th></th></tr></thead>
      <tbody>
        ${data.expenses.map((e) => `<tr>
          <td>${Dharti.fmtDate(e.expense_date)}</td>
          <td><strong>${Dharti.esc(e.unit_code || "General")}</strong></td>
          <td><span class="badge badge-slate">${Dharti.esc(Dharti.expenseLabel(e.category))}</span></td>
          <td>${Dharti.esc(e.description)}</td>
          <td class="num"><strong>${Dharti.inr(e.amount)}</strong></td>
          <td><button class="btn btn-ghost btn-sm" onclick="deleteExpense(${e.id})" style="color:var(--red);">Delete</button></td>
        </tr>`).join("")}
      </tbody>
    </table>`;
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

    document.getElementById("adm-farmers-wrap").innerHTML = `<table>
      <thead><tr><th>Farmer</th><th>Phone</th><th>Village</th><th class="num">Jobs</th><th class="num">Billed</th><th class="num">Paid</th><th class="num">Balance Due</th><th class="num">Reminders</th><th>Actions</th></tr></thead>
      <tbody>
        ${data.customers.map((c) => `<tr>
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
              ${c.balance_due > 0 ? `<button class="btn btn-accent btn-sm" onclick="sendReminder(${c.id})">Remind (Hindi)</button>` : `<span class="badge badge-green">Settled</span>`}
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  }

  window.sendReminder = async function (customerId) {
    try {
      const res = await Dharti.api("/api/reminders/send", { method: "POST", body: { customer_id: customerId } });
      Dharti.toast(res.message || "Hindi reminder sent!", "success");
      await Promise.all([loadFarmers(), loadBookings(), loadSms()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadVillages() {
    const data = await Dharti.api("/api/villages");
    document.getElementById("adm-villages-wrap").innerHTML = `<table>
      <thead><tr><th>#</th><th>Village</th><th>Tehsil</th><th class="num">Distance</th><th class="num">Registered</th><th class="num">Jobs</th><th class="num">Billed</th><th class="num">Amount Owed</th></tr></thead>
      <tbody>
        ${data.villages.map((v, i) => `<tr>
          <td>${i + 1}</td>
          <td><strong>${Dharti.esc(v.name)}</strong></td>
          <td>${Dharti.esc(v.tehsil)}</td>
          <td class="num">${v.distance_km} km</td>
          <td class="num">${v.registered_customers}</td>
          <td class="num">${v.total_jobs}</td>
          <td class="num">${Dharti.inr(v.total_billed)}</td>
          <td class="num" style="color:${v.balance_due > 0 ? "var(--red)" : "var(--text-muted)"};font-weight:${v.balance_due > 0 ? "700" : "400"};">${Dharti.inr(v.balance_due)}</td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  }

  async function loadSms() {
    const data = await Dharti.api("/api/sms");
    document.getElementById("ak-sms").textContent = data.messages.length;
    document.getElementById("ak-sms-gw").textContent = `Gateway: ${data.gateway}`;
    document.getElementById("adm-sms-mode").textContent = `Gateway: ${data.gateway}`;
    const wrap = document.getElementById("adm-sms-wrap");
    if (!data.messages.length) {
      wrap.innerHTML = `<div class="empty-state">No outgoing SMS messages logged yet.</div>`;
      return;
    }
    wrap.innerHTML = data.messages.map((m) => `
      <div class="sms-bubble">
        <div class="sms-meta">
          <span><strong>${Dharti.smsTypeLabel(m.message_type)}</strong> • To: <strong>${Dharti.esc(m.recipient_name)}</strong> (${Dharti.esc(m.recipient_phone)})</span>
          <span>${Dharti.esc(m.created_at)} • <span class="badge badge-green">${Dharti.esc(m.status)} (${Dharti.esc(m.gateway)})</span></span>
        </div>
        <div class="hindi-text">${Dharti.esc(m.message_hindi)}</div>
      </div>
    `).join("");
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
      Dharti.toast(res.message, "success");
      await Promise.all([loadBookings(), loadFarmers(), loadSms()]);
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

  document.getElementById("add-machine-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await Dharti.api("/api/machines", {
        method: "POST",
        body: {
          unit_code: document.getElementById("nm-code").value.trim(),
          category: document.getElementById("nm-cat").value,
          name: document.getElementById("nm-name").value.trim(),
          brand_model: document.getElementById("nm-model").value.trim(),
          deposit_amount: Number(document.getElementById("nm-dep").value || 0),
        },
      });
      Dharti.closeModal("add-machine-modal");
      document.getElementById("add-machine-form").reset();
      Dharti.toast("New machine added to fleet.", "success");
      await loadFleet();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  document.getElementById("btn-remind-all").addEventListener("click", async () => {
    if (!confirm("Send a simple Hindi payment reminder SMS to ALL farmers with pending dues?")) return;
    try {
      const res = await Dharti.api("/api/reminders/send", { method: "POST", body: {} });
      Dharti.toast(res.message, "success");
      await Promise.all([loadFarmers(), loadBookings(), loadSms()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  async function init() {
    state.meta = await Dharti.api("/api/meta");
    document.getElementById("op-date").value = state.meta.today;
    document.getElementById("e-date").value = state.meta.today;
    await refreshAll();
  }

  init().catch((err) => Dharti.toast(err.message, "error"));
})();
