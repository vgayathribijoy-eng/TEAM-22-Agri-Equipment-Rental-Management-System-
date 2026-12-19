/* Customer portal: live machine+operator booking, UPI/COD, Hindi SMS preview, consolidated bill */

(function () {
  Dharti.initTabs();

  const state = {
    meta: null,
    user: null,
    machinesMap: {},
    servicesMap: {},
    bookingsById: {},
    lastCheck: null,
    payingBooking: null,
    calMonth: "",
  };

  const els = {
    name: document.getElementById("b-name"),
    phone: document.getElementById("b-phone"),
    village: document.getElementById("b-village"),
    crop: document.getElementById("b-crop"),
    acres: document.getElementById("b-acres"),
    date: document.getElementById("b-date"),
    startTimeGroup: document.getElementById("start-time-group"),
    startTime: document.getElementById("b-start-time"),
    qty: document.getElementById("b-qty"),
    qtyLabel: document.getElementById("b-qty-label"),
    qtyHint: document.getElementById("b-qty-hint"),
    machine: document.getElementById("b-machine"),
    notes: document.getElementById("b-notes"),
    upiSection: document.getElementById("upi-section"),
    upiQr: document.getElementById("upi-qr-wrap"),
    upiLink: document.getElementById("upi-deep-link"),
    upiId: document.getElementById("upi-id-display"),
    payNow: document.getElementById("b-pay-now"),
    upiRef: document.getElementById("b-upi-ref"),
    errBox: document.getElementById("booking-error"),
    submitBtn: document.getElementById("b-submit-btn"),
    checkBody: document.getElementById("live-check-body"),
  };

  function populateStartTimes() {
    els.startTime.innerHTML = "";
    const sch = state.meta && state.meta.schedule;
    const wh = (sch && sch.working_hours) || { start: "06:00", end: "20:00" };
    const slots = (sch && sch.time_slots) || [];
    const enabled = slots.length
      ? slots.filter((s) => s.enabled !== false && s.time >= wh.start && s.time < wh.end).map((s) => s.time)
      : (() => {
          const arr = [];
          for (let h = 6; h <= 19; h++) for (const m of ["00", "30"]) arr.push(`${String(h).padStart(2, "0")}:${m}`);
          return arr;
        })();

    if (!enabled.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No active slots";
      els.startTime.appendChild(opt);
      return;
    }
    enabled.forEach((val) => {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = val;
      if (val === "08:00") opt.selected = true;
      els.startTime.appendChild(opt);
    });
  }

  function currentMachine() {
    return state.machinesMap[els.machine.value];
  }

  function currentService() {
    const m = currentMachine();
    return m ? state.servicesMap[m.service_code] : null;
  }

  function updateServiceFields() {
    const svc = currentService();
    if (!svc) return;
    if (svc.code === "small_tools") {
      els.startTimeGroup.style.display = "none";
      els.qtyLabel.textContent = "Number of Days *";
      els.qty.step = "1";
      els.qty.min = "1";
      if (Number(els.qty.value) < 1) els.qty.value = "1";
      els.qtyHint.textContent = "₹300 / day • Refundable security deposit added";
    } else if (svc.pricing_unit === "hour") {
      els.startTimeGroup.style.display = "flex";
      els.qtyLabel.textContent = "Hours Needed *";
      els.qty.step = "0.5";
      els.qty.min = "0.5";
      els.qtyHint.textContent = `₹${svc.rate.toLocaleString("en-IN")} / hour (diesel + operator included)`;
    } else {
      els.startTimeGroup.style.display = "flex";
      els.qtyLabel.textContent = "Acres to Cover *";
      els.qty.step = "0.5";
      els.qty.min = "0.5";
      els.qty.value = els.acres.value || "3";
      els.qtyHint.textContent = `₹${svc.rate.toLocaleString("en-IN")} / acre • Time slot auto-estimated`;
    }
  }

  function getSelectedPayMethod() {
    const checked = document.querySelector('input[name="payment_method"]:checked');
    return checked ? checked.value : "COD";
  }

  let checkTimer = null;
  function scheduleCheck() {
    clearTimeout(checkTimer);
    checkTimer = setTimeout(runAvailabilityCheck, 160);
  }

  async function runAvailabilityCheck() {
    const m = currentMachine();
    const svc = currentService();
    if (!m || !svc || !els.date.value) {
      els.checkBody.innerHTML = `<div class="alert alert-error" style="margin:0;">No machine available.</div>`;
      els.submitBtn.disabled = true;
      return;
    }
    const qty = Number(els.qty.value || 1);
    if (qty <= 0) return;

    const payload = {
      service_code: svc.code,
      booking_date: els.date.value,
      start_time: els.startTime.value || "08:00",
      quantity: qty,
      tool_category: svc.code === "small_tools" ? m.category : null,
      machine_id: m.id,
    };

    try {
      const res = await Dharti.api("/api/availability/check", { method: "POST", body: payload });
      state.lastCheck = res;
      renderLiveCheck(res, svc);
      updateUpiBox(res);
    } catch (err) {
      els.checkBody.innerHTML = `<div class="alert alert-error" style="margin:0;">${Dharti.esc(err.message)}</div>`;
      els.submitBtn.disabled = true;
    }
  }

  async function renderCalendarMonth() {
    const m = currentMachine();
    if (!m) return;
    if (!state.calMonth) state.calMonth = (els.date.value || state.meta.today).slice(0, 7);
    document.getElementById("cal-title").textContent = `${m.unit_code} — ${m.name} Availability`;
    document.getElementById("cal-month-label").textContent = state.calMonth;
    const grid = document.getElementById("cal-grid");
    grid.innerHTML = "Loading...";

    try {
      const data = await Dharti.api(`/api/calendar?machine_id=${m.id}&month=${encodeURIComponent(state.calMonth)}`);
      const anyFree = data.days.some((d) => d.available);
      document.getElementById("cal-status-note").textContent = anyFree
        ? `Showing ${m.unit_code} availability (${data.days[0]?.total_units || 1} total units in category). Click a green date to select.`
        : `No machine available in ${state.calMonth}. Please try next month.`;

      grid.innerHTML = data.days.map((d) => {
        const bg = d.available ? "var(--primary-soft)" : "#fee2e2";
        const fg = d.available ? "var(--primary)" : "#991b1b";
        const border = d.date === els.date.value ? "2px solid var(--primary)" : "1px solid var(--border)";
        return `<button type="button" ${d.available ? "" : "disabled"} title="${Dharti.esc(d.reason)}"
          onclick="selectCalDate('${d.date}')"
          style="padding:8px 4px;border-radius:8px;background:${bg};color:${fg};border:${border};cursor:${d.available ? "pointer" : "not-allowed"};font-weight:700;font-size:0.85rem;">
          ${d.day}<div style="font-size:0.65rem;font-weight:500;">${d.available ? `${d.free_units} free` : "Full"}</div>
        </button>`;
      }).join("");
    } catch (err) {
      grid.innerHTML = `<div class="alert alert-error">${Dharti.esc(err.message)}</div>`;
    }
  }

  window.selectCalDate = function (isoDate) {
    els.date.value = isoDate;
    Dharti.closeModal("calendar-modal");
    scheduleCheck();
  };

  function shiftCalMonth(delta) {
    const [y, m] = (state.calMonth || state.meta.today.slice(0, 7)).split("-").map(Number);
    const dt = new Date(y, m - 1 + delta, 1);
    state.calMonth = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
    renderCalendarMonth();
  }

  function updateUpiBox(res) {
    const show = getSelectedPayMethod() === "UPI";
    els.upiSection.style.display = show ? "block" : "none";
    if (show && res) {
      els.upiId.textContent = res.upi_id;
      els.upiLink.href = res.upi_link;
      els.upiQr.innerHTML = Dharti.renderUpiQrSvg(res.upi_id, res.pricing.total_amount);
    }
  }

  function renderLiveCheck(res, svc) {
    const p = res.pricing;
    const isDay = svc.pricing_unit === "day";
    const slotText = isDay
      ? `${Dharti.fmtDate(res.booking_date)} to ${Dharti.fmtDate(res.end_date)} (${p.quantity} day${p.quantity > 1 ? "s" : ""})`
      : `${Dharti.fmtDate(res.booking_date)} • ${res.start_time} – ${res.end_time} (${res.duration_hours} hr${res.duration_hours > 1 ? "s" : ""})`;

    let statusHtml = "";
    if (res.available) {
      statusHtml = `
        <div class="alert alert-success" style="margin-bottom:12px;">
          <strong>Slot Available!</strong> Ready to book.
          <div style="font-size:0.84rem;margin-top:4px;">${Dharti.esc(slotText)}</div>
        </div>
        <div style="display:grid;gap:6px;font-size:0.88rem;margin-bottom:12px;">
          <div class="flex-between"><span>Assigned Unit:</span><strong>${Dharti.esc(res.selected_machine.unit_code)}</strong></div>
          ${res.selected_tractor ? `<div class="flex-between"><span>Pulling Tractor:</span><strong>${Dharti.esc(res.selected_tractor.unit_code)}</strong></div>` : ""}
          ${svc.requires_operator
            ? `<div class="flex-between"><span>Operator Free:</span><strong>${res.free_operators.length} free (Auto: ${Dharti.esc(res.selected_operator.name)})</strong></div>`
            : `<div class="flex-between"><span>Operator:</span><span class="badge badge-slate">Not needed (take home)</span></div>`}
        </div>`;
      els.submitBtn.disabled = false;
    } else {
      statusHtml = `
        <div class="alert alert-error" style="margin-bottom:12px;">
          <strong>Slot Unavailable</strong>
          <div style="font-size:0.84rem;margin-top:4px;">${Dharti.esc(res.reason)}</div>
        </div>`;
      els.submitBtn.disabled = true;
    }

    const priceHtml = `
      <div style="border-top:1px solid var(--border);padding-top:12px;display:grid;gap:6px;font-size:0.9rem;">
        <div class="flex-between"><span>Rate:</span><span>${Dharti.inr(p.rate)} / ${p.billing_unit}</span></div>
        <div class="flex-between"><span>Quantity:</span><span>${p.quantity} ${p.billing_unit}(s)</span></div>
        <div class="flex-between"><span>Rental Charge:</span><strong>${Dharti.inr(p.subtotal)}</strong></div>
        ${p.deposit_amount > 0 ? `<div class="flex-between"><span>Refundable Deposit:</span><strong>${Dharti.inr(p.deposit_amount)}</strong></div>` : ""}
        <div class="flex-between" style="font-size:1.12rem;border-top:1px dashed var(--border-strong);padding-top:8px;margin-top:4px;">
          <strong>Estimated Total</strong>
          <strong style="color:var(--primary);">${Dharti.inr(p.total_amount)}</strong>
        </div>
      </div>`;

    els.checkBody.innerHTML = statusHtml + priceHtml;
  }

  async function submitBooking(e) {
    e.preventDefault();
    els.errBox.style.display = "none";
    const m = currentMachine();
    const svc = currentService();
    if (!m || !svc) return;
    const payMethod = getSelectedPayMethod();
    els.submitBtn.disabled = true;
    els.submitBtn.textContent = "Confirming & sending Hindi SMS...";

    try {
      const res = await Dharti.api("/api/bookings", {
        method: "POST",
        body: {
          farmer_name: els.name.value.trim(),
          farmer_phone: els.phone.value.trim(),
          village_id: Number(els.village.value),
          crop: els.crop.value,
          land_acres: Number(els.acres.value),
          service_code: svc.code,
          tool_category: svc.code === "small_tools" ? m.category : null,
          booking_date: els.date.value,
          start_time: els.startTime.value || "08:00",
          quantity: Number(els.qty.value),
          machine_id: m.id,
          field_notes: els.notes.value.trim(),
          payment_method: payMethod,
          pay_now: payMethod === "UPI" && els.payNow.checked,
          upi_ref: els.upiRef.value.trim(),
        },
      });
      showConfirmationModal(res.booking, res.sms);
      Dharti.toast("Booking confirmed! Hindi SMS sent to your phone.", "success");
      await Promise.all([loadMyBookings(), loadMyBill(), loadMySms(), runAvailabilityCheck()]);
    } catch (err) {
      els.errBox.textContent = err.message;
      els.errBox.style.display = "block";
      Dharti.toast(err.message, "error");
    } finally {
      els.submitBtn.disabled = false;
      els.submitBtn.textContent = "Confirm Booking & Send Hindi SMS";
    }
  }

  function showConfirmationModal(b, sms) {
    const body = document.getElementById("confirm-modal-body");
    body.innerHTML = `
      <div class="alert alert-success">
        Booking <strong>${Dharti.esc(b.booking_code)}</strong> is confirmed for <strong>${Dharti.fmtDate(b.booking_date)}</strong> (${b.start_time}–${b.end_time}).
      </div>
      <div style="display:grid;gap:6px;font-size:0.9rem;margin-bottom:14px;">
        <div class="flex-between"><span>Machine:</span><strong>${Dharti.esc(b.service_name_en)} (${Dharti.esc(b.unit_code)})</strong></div>
        ${b.coupled_tractor_code ? `<div class="flex-between"><span>Pulling Tractor:</span><strong>${Dharti.esc(b.coupled_tractor_code)}</strong></div>` : ""}
        ${b.operator_name ? `<div class="flex-between"><span>Operator:</span><strong>${Dharti.esc(b.operator_name)} (${Dharti.esc(b.operator_phone)})</strong></div>` : ""}
        <div class="flex-between"><span>Total Amount:</span><strong>${Dharti.inr(b.total_amount)} (${b.payment_method} • ${b.payment_status.toUpperCase()})</strong></div>
      </div>
      <div class="sms-bubble">
        <div class="sms-meta">
          <strong>Auto Hindi SMS sent to ${Dharti.esc(sms.recipient_phone)}</strong>
          <span class="badge badge-green">${Dharti.esc(sms.gateway)} • ${Dharti.esc(sms.status)}</span>
        </div>
        <div class="hindi-text">${Dharti.esc(sms.message_hindi)}</div>
      </div>
      <div class="flex gap-1 mt-2" style="justify-content:flex-end;">
        <a href="/bill/${b.customer_id}" target="_blank" class="btn btn-outline btn-sm">Print Bill</a>
        <button type="button" class="btn btn-primary btn-sm" onclick="Dharti.closeModal('confirm-modal')">Done</button>
      </div>
    `;
    Dharti.openModal("confirm-modal");
  }

  async function loadMyBookings() {
    const wrap = document.getElementById("my-bookings-wrap");
    try {
      const data = await Dharti.api("/api/bookings");
      if (!data.bookings.length) {
        wrap.innerHTML = `<div class="empty-state">No bookings yet. Book your first machine in the first tab!</div>`;
        return;
      }
      state.bookingsById = {};
      data.bookings.forEach((b) => { state.bookingsById[b.id] = b; });
      wrap.innerHTML = `<table>
        <thead><tr>
          <th>Code</th><th>Date &amp; Slot</th><th>Machine &amp; Operator</th><th>Crop / Qty</th>
          <th class="num">Total</th><th class="num">Due</th><th>Payment</th><th>Status</th><th>Actions</th>
        </tr></thead>
        <tbody>
          ${data.bookings.map((b) => `<tr>
            <td><strong>${Dharti.esc(b.booking_code)}</strong></td>
            <td>${Dharti.fmtDate(b.booking_date)}<br><span class="field-hint">${b.billing_unit === "day" ? `to ${Dharti.fmtDate(b.end_date)}` : `${b.start_time}–${b.end_time}`}</span></td>
            <td>${Dharti.esc(b.service_name_en)} (${Dharti.esc(b.unit_code)})${b.coupled_tractor_code ? ` + ${Dharti.esc(b.coupled_tractor_code)}` : ""}<br><span class="field-hint">${b.operator_name ? `Op: ${Dharti.esc(b.operator_name)} (${Dharti.esc(b.operator_phone)})` : "Take-home tool"}</span></td>
            <td>${Dharti.esc(b.crop)}<br><span class="field-hint">${b.quantity} ${b.billing_unit}(s) • ${b.land_acres} ac</span></td>
            <td class="num"><strong>${Dharti.inr(b.total_amount)}</strong>${b.deposit_amount > 0 ? `<br><span class="field-hint">incl. ${Dharti.inr(b.deposit_amount)} dep.</span>` : ""}</td>
            <td class="num" style="color:${b.due_amount > 0 ? "var(--red)" : "var(--green)"};font-weight:700;">${Dharti.inr(b.due_amount)}</td>
            <td>${b.payment_method}<br>${Dharti.statusBadge(b.payment_status)}</td>
            <td>${Dharti.statusBadge(b.status)}</td>
            <td>
              <div class="flex gap-1" style="flex-wrap:wrap;">
                ${b.status !== "cancelled" && b.due_amount > 0 ? `<button class="btn btn-accent btn-sm" onclick="openPayModal(${b.id})">Pay UPI</button>` : ""}
                ${b.status !== "cancelled" && b.status !== "completed" ? `<button class="btn btn-danger btn-sm" onclick="cancelBooking(${b.id}, '${Dharti.esc(b.booking_code)}')">Cancel</button>` : ""}
              </div>
            </td>
          </tr>`).join("")}
        </tbody>
      </table>`;
    } catch (err) {
      wrap.innerHTML = `<div class="empty-state">${Dharti.esc(err.message)}</div>`;
    }
  }

  window.cancelBooking = async function (id, code) {
    if (!confirm(`Cancel booking ${code}? This will free the machine and operator slot.`)) return;
    try {
      await Dharti.api(`/api/bookings/${id}/cancel`, { method: "POST" });
      Dharti.toast(`Booking ${code} cancelled.`, "success");
      await Promise.all([loadMyBookings(), loadMyBill(), runAvailabilityCheck()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  window.openPayModal = function (bookingId) {
    const b = state.bookingsById[bookingId];
    if (!b) return;
    state.payingBooking = b;
    const upiId = (state.meta && state.meta.upi_id) || "dhartiagri@upi";
    const body = document.getElementById("pay-modal-body");
    body.innerHTML = `
      <div class="mb-2">
        Booking <strong>${Dharti.esc(b.booking_code)}</strong> • Balance Due: <strong style="color:var(--red);font-size:1.15rem;">${Dharti.inr(b.due_amount)}</strong>
      </div>
      <div class="upi-box mb-2">
        <div>${Dharti.renderUpiQrSvg(upiId, b.due_amount)}</div>
        <div>
          <strong>Scan or Pay via UPI</strong>
          <div style="font-size:0.86rem;">UPI ID: <code>${Dharti.esc(upiId)}</code></div>
          <a href="upi://pay?pa=${encodeURIComponent(upiId)}&pn=Dharti+Agri+Rentals&am=${b.due_amount}&cu=INR&tn=${encodeURIComponent(b.booking_code)}" class="btn btn-accent btn-sm mt-1">Open UPI App</a>
        </div>
      </div>
      <div class="form-group mb-2">
        <label for="pay-ref-input">UPI Reference / UTR Number (optional)</label>
        <input id="pay-ref-input" type="text" placeholder="e.g. 435612349876" />
      </div>
      <button type="button" class="btn btn-primary" style="width:100%;" onclick="confirmUpiPayment()">
        Confirm ₹${Number(b.due_amount).toLocaleString("en-IN")} Paid via UPI
      </button>
    `;
    Dharti.openModal("pay-modal");
  };

  window.confirmUpiPayment = async function () {
    const b = state.payingBooking;
    if (!b) return;
    try {
      const ref = document.getElementById("pay-ref-input").value.trim();
      const res = await Dharti.api(`/api/bookings/${b.id}/pay`, {
        method: "POST",
        body: { method: "UPI", amount: b.due_amount, reference: ref },
      });
      Dharti.closeModal("pay-modal");
      Dharti.toast(res.message, "success");
      await Promise.all([loadMyBookings(), loadMyBill(), loadMySms()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function loadMyBill() {
    const wrap = document.getElementById("my-bill-wrap");
    const banner = document.getElementById("cust-reminder-banner");
    try {
      const bill = await Dharti.api(`/api/bills/${window.CURRENT_USER.id}`);
      const s = bill.summary;

      if (bill.reminder && bill.reminder.active) {
        banner.style.display = "block";
        banner.innerHTML = `
          <div class="flex-between">
            <div>
              <strong>Payment Reminder:</strong> ${Dharti.inr(bill.reminder.due_amount)} due across ${bill.reminder.unpaid_count} job(s).
              <div class="hindi-text" style="font-size:0.84rem;margin-top:4px;">${Dharti.esc(bill.reminder.message_hi)}</div>
            </div>
            <button type="button" class="btn btn-accent btn-sm" onclick="document.querySelector('[data-tab=tab-bill]').click()">View Clear Bill</button>
          </div>
        `;
      } else {
        banner.style.display = "none";
      }

      wrap.innerHTML = `
        <div class="flex-between mb-2">
          <div>
            <h2 style="margin:0;color:var(--primary);">Consolidated Farmer Statement</h2>
            <p class="muted" style="margin:2px 0 0;">${Dharti.esc(bill.customer.name)} • ${Dharti.esc(bill.customer.phone)} • ${Dharti.esc(bill.customer.village_name || "")}</p>
          </div>
          <a href="/bill/${bill.customer.id}" target="_blank" class="btn btn-primary btn-sm">Open Printable Bill</a>
        </div>

        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-label">Jobs</div><div class="kpi-value">${s.job_count}</div><div class="kpi-sub">${s.total_acres} ac • ${s.total_hours} hr • ${s.total_days} day</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Billed</div><div class="kpi-value">${Dharti.inr(s.total_billed)}</div><div class="kpi-sub">Deposits: ${Dharti.inr(s.total_deposit)}</div></div>
          <div class="kpi-card green"><div class="kpi-label">Total Paid</div><div class="kpi-value">${Dharti.inr(s.total_paid)}</div><div class="kpi-sub">UPI / COD received</div></div>
          <div class="kpi-card ${s.balance_due > 0 ? "red" : "green"}"><div class="kpi-label">Balance Due</div><div class="kpi-value">${Dharti.inr(s.balance_due)}</div><div class="kpi-sub">${s.unpaid_count} pending job(s)</div></div>
        </div>

        <div class="table-wrap">
          <table>
            <thead><tr>
              <th>Booking</th><th>Date</th><th>Machine</th><th>Crop</th>
              <th class="num">Acres</th><th class="num">Hours</th><th class="num">Days</th>
              <th class="num">Rate</th><th class="num">Deposit</th><th class="num">Total</th>
              <th class="num">Paid</th><th class="num">Due</th><th>Status</th>
            </tr></thead>
            <tbody>
              ${bill.items.map((it) => `<tr>
                <td><strong>${Dharti.esc(it.booking_code)}</strong></td>
                <td>${Dharti.fmtDate(it.booking_date)}</td>
                <td>${Dharti.esc(it.service_name_en)} (${Dharti.esc(it.unit_code)})</td>
                <td>${Dharti.esc(it.crop)}</td>
                <td class="num">${it.acres_logged || "—"}</td>
                <td class="num">${it.hours_logged || "—"}</td>
                <td class="num">${it.days_logged || "—"}</td>
                <td class="num">${Dharti.inr(it.rate)}/${it.billing_unit}</td>
                <td class="num">${it.deposit_amount > 0 ? Dharti.inr(it.deposit_amount) : "—"}</td>
                <td class="num"><strong>${Dharti.inr(it.total_amount)}</strong></td>
                <td class="num">${Dharti.inr(it.paid_amount)}</td>
                <td class="num" style="color:${it.due_amount > 0 ? "var(--red)" : "var(--green)"};font-weight:700;">${Dharti.inr(it.due_amount)}</td>
                <td>${Dharti.statusBadge(it.payment_status)}</td>
              </tr>`).join("") || `<tr><td colspan="13" class="empty-state">No jobs billed yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      `;
    } catch (err) {
      wrap.innerHTML = `<div class="empty-state">${Dharti.esc(err.message)}</div>`;
    }
  }

  async function loadMySms() {
    const list = document.getElementById("my-sms-list");
    try {
      const data = await Dharti.api("/api/sms");
      document.getElementById("sms-mode-badge").textContent = `Gateway: ${data.gateway}`;
      if (!data.messages.length) {
        list.innerHTML = `<div class="empty-state">No SMS messages yet. Book a machine to receive an automatic Hindi confirmation!</div>`;
        return;
      }
      list.innerHTML = data.messages.map((m) => `
        <div class="sms-bubble">
          <div class="sms-meta">
            <span><strong>${Dharti.smsTypeLabel(m.message_type)}</strong> • To: ${Dharti.esc(m.recipient_phone)}</span>
            <span>${Dharti.esc(m.created_at)} • <span class="badge badge-green">${Dharti.esc(m.status)} (${Dharti.esc(m.gateway)})</span></span>
          </div>
          <div class="hindi-text">${Dharti.esc(m.message_hindi)}</div>
        </div>
      `).join("");
    } catch (err) {
      list.innerHTML = `<div class="empty-state">${Dharti.esc(err.message)}</div>`;
    }
  }

  async function init() {
    const [meRes, meta] = await Promise.all([Dharti.api("/api/auth/me"), Dharti.api("/api/meta")]);
    const user = meRes.user;
    if (!user) { location.href = "/login"; return; }
    window.CURRENT_USER = user;
    state.user = user;
    state.meta = meta;

    document.getElementById("cust-welcome").innerHTML = `Welcome, <strong>${Dharti.esc(user.name)}</strong> (${Dharti.esc(user.phone)}${user.village_name ? ` • ${Dharti.esc(user.village_name)}` : ""})`;
    document.getElementById("btn-print-bill").href = `/bill/${user.id}`;
    els.name.value = user.name || "";
    els.phone.value = user.phone || "";
    els.email.value = user.email || "";

    populateStartTimes();
    meta.services.forEach((s) => { state.servicesMap[s.code] = s; });

    els.village.innerHTML = meta.villages.map((v) => {
      const sel = user.village_id === v.id ? "selected" : "";
      return `<option value="${v.id}" ${sel}>${Dharti.esc(v.name)} (${Dharti.esc(v.tehsil)})</option>`;
    }).join("");

    if (!meta.machines.length) {
      els.machine.innerHTML = `<option value="">No machines available</option>`;
    } else {
      els.machine.innerHTML = meta.machines.map((m) => {
        state.machinesMap[String(m.id)] = m;
        return `<option value="${m.id}">${Dharti.esc(m.unit_code)} — ${Dharti.esc(m.name)} (${Dharti.inr(m.rate)}/${m.pricing_unit})</option>`;
      }).join("");
    }

    els.date.value = meta.today;
    state.calMonth = meta.today.slice(0, 7);
    updateServiceFields();

    els.machine.addEventListener("change", () => {
      updateServiceFields();
      scheduleCheck();
      Dharti.openModal("calendar-modal");
      renderCalendarMonth();
    });
    document.getElementById("btn-open-cal").addEventListener("click", () => {
      Dharti.openModal("calendar-modal");
      renderCalendarMonth();
    });
    document.getElementById("cal-prev").addEventListener("click", () => shiftCalMonth(-1));
    document.getElementById("cal-next").addEventListener("click", () => shiftCalMonth(1));

    els.acres.addEventListener("input", () => {
      const svc = currentService();
      if (svc && svc.pricing_unit === "acre") els.qty.value = els.acres.value;
      scheduleCheck();
    });
    [els.date, els.startTime, els.qty].forEach((el) => {
      el.addEventListener("change", scheduleCheck);
      el.addEventListener("input", scheduleCheck);
    });
    document.querySelectorAll('input[name="payment_method"]').forEach((r) => {
      r.addEventListener("change", () => updateUpiBox(state.lastCheck));
    });
    document.getElementById("booking-form").addEventListener("submit", submitBooking);

    await Promise.all([runAvailabilityCheck(), loadMyBookings(), loadMyBill(), loadMySms()]);
  }

  init().catch((err) => Dharti.toast(err.message, "error"));
})();
