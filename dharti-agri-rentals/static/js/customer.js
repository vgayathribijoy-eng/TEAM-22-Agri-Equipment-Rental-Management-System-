/* Customer portal: live machine+operator booking, UPI/COD, Hindi SMS preview, consolidated bill */

(function () {
  Dharti.initTabs();

  const state = {
    meta: null,
    servicesMap: {},
    bookingsById: {},
    lastCheck: null,
    payingBooking: null,
    preferredMachineId: null,
  };

  const els = {
    name: document.getElementById("b-name"),
    phone: document.getElementById("b-phone"),
    email: document.getElementById("b-email"),
    village: document.getElementById("b-village"),
    crop: document.getElementById("b-crop"),
    acres: document.getElementById("b-acres"),
    serviceSearch: document.getElementById("b-service-search"),
    service: document.getElementById("b-service"),
    toolCatGroup: document.getElementById("tool-cat-group"),
    toolCat: document.getElementById("b-tool-cat"),
    date: document.getElementById("b-date"),
    startTimeGroup: document.getElementById("start-time-group"),
    startTime: document.getElementById("b-start-time"),
    days: document.getElementById("b-days"),
    daysHint: document.getElementById("b-days-hint"),
    hours: document.getElementById("b-hours"),
    hoursHint: document.getElementById("b-hours-hint"),
    qtyGroup: document.getElementById("qty-group"),
    qty: document.getElementById("b-qty"),
    qtyLabel: document.getElementById("b-qty-label"),
    qtyHint: document.getElementById("b-qty-hint"),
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

  function todayIsoLocal() {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  }

  function tomorrowIsoLocal() {
    const dt = new Date();
    dt.setDate(dt.getDate() + 1);
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  }

  function nowMinutesLocal() {
    const now = new Date();
    return now.getHours() * 60 + now.getMinutes();
  }

  function populateStartTimes(preferredVal) {
    const today = todayIsoLocal();
    const isToday = (els.date.value || today) === today;
    const nowMin = nowMinutesLocal();
    const prevVal = preferredVal || els.startTime.value || "08:00";

    els.startTime.innerHTML = "";
    let firstValid = null;
    const adminSlots = (state.meta && Array.isArray(state.meta.time_slots) && state.meta.time_slots.length)
      ? state.meta.time_slots
      : null;

    if (adminSlots) {
      const seen = new Set();
      adminSlots.forEach((slot) => {
        if (seen.has(slot.start_time)) return;
        seen.add(slot.start_time);
        const [sh, sm] = slot.start_time.split(":").map(Number);
        const slotMin = sh * 60 + sm;
        if (isToday && slotMin < nowMin) return;
        const opt = document.createElement("option");
        opt.value = slot.start_time;
        opt.textContent = `${slot.label} (${slot.start_time}–${slot.end_time})`;
        els.startTime.appendChild(opt);
        if (!firstValid) firstValid = slot.start_time;
      });
    } else {
      for (let h = 6; h <= 19; h++) {
        for (const m of ["00", "30"]) {
          const slotMin = h * 60 + Number(m);
          if (isToday && slotMin < nowMin) continue;
          const val = `${String(h).padStart(2, "0")}:${m}`;
          const opt = document.createElement("option");
          opt.value = val;
          opt.textContent = val;
          els.startTime.appendChild(opt);
          if (!firstValid) firstValid = val;
        }
      }
    }

    if (!firstValid) {
      // No slots remaining today; shift date to tomorrow
      els.date.value = tomorrowIsoLocal();
      populateStartTimes("08:00");
      return;
    }

    const hasPrev = Array.from(els.startTime.options).some((o) => o.value === prevVal);
    els.startTime.value = hasPrev ? prevVal : firstValid;
  }

  function currentService() {
    return state.servicesMap[els.service.value];
  }

  function syncCalculatedQty() {
    const svc = currentService();
    if (!svc) return;
    const d = Math.max(0, Number(els.days.value || 0));
    const h = Math.max(0, Number(els.hours.value || 0));
    if (svc.pricing_unit === "hour") {
      const effDays = Math.max(1, d);
      const effHrs = Math.max(0.5, h || 1);
      els.qty.value = (effDays * effHrs).toFixed(1).replace(/\.0$/, "");
    } else if (svc.pricing_unit === "day") {
      const eff = d + h / 24;
      els.qty.value = Math.max(0.25, Math.round(eff * 100) / 100);
    }
  }

  function updateServiceFields() {
    const svc = currentService();
    if (!svc) return;
    if (svc.code === "small_tools") {
      els.toolCatGroup.style.display = "flex";
      els.startTimeGroup.style.display = "none";
      els.days.min = "0";
      if (Number(els.days.value) < 1 && Number(els.hours.value) <= 0) els.days.value = "1";
      els.hours.min = "0";
      els.hours.max = "23.5";
      els.daysHint.textContent = "Full days (₹300/day)";
      els.hoursHint.textContent = "Extra hours (pro-rata hrs/24)";
      els.qtyLabel.textContent = "Calculated Billable Days";
      els.qty.readOnly = true;
      els.qty.step = "0.01";
      els.qty.min = "0.25";
      syncCalculatedQty();
      els.qtyHint.textContent = "₹300 / day • Refundable security deposit added to total bill";
    } else if (svc.pricing_unit === "hour") {
      els.toolCatGroup.style.display = "none";
      els.startTimeGroup.style.display = "flex";
      els.days.min = "1";
      if (Number(els.days.value) < 1) els.days.value = "1";
      els.hours.min = "0.5";
      els.hours.max = "14";
      if (Number(els.hours.value) < 0.5) els.hours.value = "3";
      els.daysHint.textContent = "Number of days";
      els.hoursHint.textContent = "Hours per day (06:00–20:00)";
      els.qtyLabel.textContent = "Total Hours (Days × Hrs)";
      els.qty.readOnly = true;
      els.qty.step = "0.5";
      els.qty.min = "0.5";
      syncCalculatedQty();
      els.qtyHint.textContent = `₹${svc.rate.toLocaleString("en-IN")} / hour (diesel + operator included)`;
    } else {
      els.toolCatGroup.style.display = "none";
      els.startTimeGroup.style.display = "flex";
      els.days.min = "1";
      if (Number(els.days.value) < 1) els.days.value = "1";
      els.hours.min = "0.5";
      els.hours.max = "14";
      const estHrs = Math.max(1, Math.ceil((Number(els.acres.value || 3) * (svc.default_hours_per_unit || 0.75)) * 2) / 2);
      if (Number(els.hours.value) <= 0) els.hours.value = String(estHrs);
      els.daysHint.textContent = "Number of days";
      els.hoursHint.textContent = "Working hours per day";
      els.qtyLabel.textContent = "Acres to Cover *";
      els.qty.readOnly = false;
      els.qty.step = "0.5";
      els.qty.min = "0.5";
      els.qty.value = els.acres.value || "3";
      els.qtyHint.textContent = `₹${svc.rate.toLocaleString("en-IN")} / acre • Days & hours set your schedule`;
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
    const svc = currentService();
    if (!svc || !els.date.value) return;
    syncCalculatedQty();
    const qty = Number(els.qty.value || 1);
    if (qty <= 0) return;

    const payload = {
      service_code: svc.code,
      booking_date: els.date.value,
      start_time: els.startTime.value || "08:00",
      quantity: qty,
      days: Number(els.days.value || 0),
      hours: Number(els.hours.value || 0),
      tool_category: svc.code === "small_tools" ? els.toolCat.value : null,
      machine_id: state.preferredMachineId || null,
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

  function createCombo({ inputEl, hiddenEl, menuEl, onSelect }) {
    let items = [];
    function render(query) {
      const q = (query || "").trim().toLowerCase();
      const matched = q
        ? items.filter((it) => (it.search || it.label).toLowerCase().includes(q))
        : items;
      if (!matched.length) {
        menuEl.innerHTML = `<div class="combo-empty">No matching items</div>`;
        return;
      }
      menuEl.innerHTML = matched.map((it) =>
        `<div class="combo-item${String(it.value) === String(hiddenEl.value) ? " active" : ""}" data-val="${Dharti.esc(it.value)}">${Dharti.esc(it.label)}</div>`
      ).join("");
      menuEl.querySelectorAll(".combo-item").forEach((el) => {
        el.addEventListener("mousedown", (ev) => {
          ev.preventDefault();
          const chosen = items.find((it) => String(it.value) === el.dataset.val);
          if (chosen) {
            hiddenEl.value = chosen.value;
            inputEl.value = chosen.value ? chosen.label : "";
            menuEl.classList.remove("open");
            if (onSelect) onSelect(chosen);
          }
        });
      });
    }
    inputEl.addEventListener("focus", () => {
      render("");
      menuEl.classList.add("open");
    });
    inputEl.addEventListener("click", () => {
      render("");
      menuEl.classList.add("open");
    });
    inputEl.addEventListener("input", () => {
      render(inputEl.value);
      menuEl.classList.add("open");
    });
    inputEl.addEventListener("blur", () => {
      setTimeout(() => menuEl.classList.remove("open"), 150);
    });
    return {
      setItems(nextItems) {
        items = nextItems;
        render(inputEl.value);
      },
      setValue(val) {
        const found = items.find((it) => String(it.value) === String(val));
        hiddenEl.value = found ? found.value : "";
        inputEl.value = found && found.value ? found.label : "";
      },
    };
  }

  let serviceCombo = null;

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
        <div class="flex-between"><span>Duration:</span><span>${p.days || 1} day(s), ${p.hours || res.duration_hours} hr(s)/day</span></div>
        <div class="flex-between"><span>Rate:</span><span>${Dharti.inr(p.rate)} / ${p.billing_unit}</span></div>
        <div class="flex-between"><span>Billable Quantity:</span><span>${p.quantity} ${p.billing_unit}(s)</span></div>
        <div class="flex-between"><span>Bill Amount (Rental):</span><strong>${Dharti.inr(p.subtotal)}</strong></div>
        <div class="flex-between"><span>Deposit Added:</span><strong>${Dharti.inr(p.deposit_amount)}</strong></div>
        <div class="flex-between" style="font-size:1.12rem;border-top:1px dashed var(--border-strong);padding-top:8px;margin-top:4px;">
          <strong>Total Bill Amount (incl. Deposit)</strong>
          <strong style="color:var(--primary);">${Dharti.inr(p.total_amount)}</strong>
        </div>
      </div>`;

    els.checkBody.innerHTML = statusHtml + priceHtml;
  }

  async function submitBooking(e) {
    e.preventDefault();
    els.errBox.style.display = "none";
    const svc = currentService();
    const payMethod = getSelectedPayMethod();
    els.submitBtn.disabled = true;
    els.submitBtn.textContent = "Confirming booking...";

    try {
      const res = await Dharti.api("/api/bookings", {
        method: "POST",
        body: {
          farmer_name: els.name.value.trim(),
          farmer_phone: els.phone.value.trim(),
          email: els.email ? els.email.value.trim() : "",
          village_id: Number(els.village.value),
          crop: els.crop.value,
          land_acres: Number(els.acres.value),
          service_code: svc.code,
          tool_category: svc.code === "small_tools" ? els.toolCat.value : null,
          machine_id: state.preferredMachineId || null,
          booking_date: els.date.value,
          start_time: els.startTime.value || "08:00",
          days: Number(els.days.value || 0),
          hours: Number(els.hours.value || 0),
          quantity: Number(els.qty.value),
          field_notes: els.notes.value.trim(),
          payment_method: payMethod,
          pay_now: payMethod === "UPI" && els.payNow.checked,
          upi_ref: els.upiRef.value.trim(),
          whatsapp_consent: Boolean(document.getElementById("b-wa-consent")?.checked),
        },
      });
      showConfirmationModal(res.booking, res.notifications, res.email_result);
      Dharti.toast("Booking confirmed!", "success");
      await Promise.all([loadMyBookings(), loadMyBill(), runAvailabilityCheck()]);
    } catch (err) {
      els.errBox.textContent = err.message;
      els.errBox.style.display = "block";
      Dharti.toast(err.message, "error");
    } finally {
      els.submitBtn.disabled = false;
      els.submitBtn.textContent = "Confirm Booking";
    }
  }

  function notifBadge(status) {
    const map = {
      delivered: ["badge-green", "Delivered"],
      read: ["badge-green", "Read"],
      sent: ["badge-green", "Sent"],
      queued: ["badge-amber", "Queued"],
      failed: ["badge-red", "Failed"],
      undelivered: ["badge-red", "Undelivered"],
      not_sent: ["badge-slate", "Not Sent"],
      skipped_no_consent: ["badge-slate", "Not Sent (No Consent)"],
    };
    const [cls, label] = map[status] || ["badge-slate", status || "Not Sent"];
    return `<span class="badge ${cls}">${Dharti.esc(label)}</span>`;
  }

  function renderNotifBox(title, n, bookingId, channel) {
    if (!n) return "";
    const canRetry = ["failed", "undelivered", "not_sent"].includes(n.delivery_status);
    const waDigits = String(n.phone || "").replace(/\D/g, "").slice(-10);
    const waLink = channel === "whatsapp" && waDigits.length === 10 && n.message_hindi
      ? `https://wa.me/91${waDigits}?text=${encodeURIComponent(n.message_hindi)}`
      : "";
    return `
      <div style="border:1px solid var(--border);border-radius:8px;padding:10px 12px;background:var(--surface-elevated);margin-top:8px;">
        <div class="flex-between" style="gap:8px;margin-bottom:6px;">
          <strong>${Dharti.esc(title)} (${Dharti.esc(n.phone)})</strong>
          <div class="flex gap-1" style="align-items:center;">
            ${notifBadge(n.delivery_status)}
            ${waLink ? `<a href="${waLink}" target="_blank" rel="noopener" class="btn btn-whatsapp btn-sm">Open in WhatsApp</a>` : ""}
            ${canRetry ? `<button type="button" class="btn btn-outline btn-sm" data-cust-retry="${channel}" data-bk="${bookingId}">Retry</button>` : ""}
          </div>
        </div>
        ${n.error_details ? `<div class="field-hint" style="margin-bottom:6px;">${Dharti.esc(n.error_details)}</div>` : ""}
        <div class="sms-bubble hindi-text" style="font-size:0.82rem;margin:0;">${Dharti.esc(n.message_hindi)}</div>
      </div>`;
  }

  function showConfirmationModal(b, notifications, emailResult) {
    const body = document.getElementById("confirm-modal-body");
    const waN = notifications && notifications.whatsapp;
    const emailHtml = emailResult
      ? `<div class="alert ${emailResult.status === "SENT" ? "alert-success" : "alert-warning"}" style="margin-top:8px;">
          ${emailResult.status === "SENT"
            ? `Bill emailed to <strong>${Dharti.esc(emailResult.recipient)}</strong>.`
            : `Email status (${Dharti.esc(emailResult.status)}): ${Dharti.esc(emailResult.error || "Check .env SMTP settings")}`}
        </div>`
      : "";
    body.innerHTML = `
      <div class="alert alert-success">
        Booking <strong>${Dharti.esc(b.booking_code)}</strong> is confirmed for <strong>${Dharti.fmtDate(b.booking_date)}</strong>${b.end_date && b.end_date !== b.booking_date ? ` to <strong>${Dharti.fmtDate(b.end_date)}</strong>` : ""} (${b.start_time}–${b.end_time}).
      </div>
      <div style="display:grid;gap:6px;font-size:0.9rem;margin-bottom:14px;">
        <div class="flex-between"><span>Machine:</span><strong>${Dharti.esc(b.service_name_en)} (${Dharti.esc(b.unit_code)})</strong></div>
        ${b.coupled_tractor_code ? `<div class="flex-between"><span>Pulling Tractor:</span><strong>${Dharti.esc(b.coupled_tractor_code)}</strong></div>` : ""}
        ${b.operator_name ? `<div class="flex-between"><span>Operator:</span><strong>${Dharti.esc(b.operator_name)} (${Dharti.esc(b.operator_phone)})</strong></div>` : ""}
        <div class="flex-between"><span>Duration:</span><strong>${b.days_logged || 1} day(s), ${b.hours_logged || b.duration_hours} hr(s)</strong></div>
        <div class="flex-between"><span>Bill Amount (Rental):</span><strong>${Dharti.inr(b.subtotal)}</strong></div>
        <div class="flex-between"><span>Deposit Added:</span><strong>${Dharti.inr(b.deposit_amount)}</strong></div>
        <div class="flex-between" style="border-top:1px dashed var(--border-strong);padding-top:6px;">
          <strong>Total Bill Amount:</strong>
          <strong style="color:var(--primary);">${Dharti.inr(b.total_amount)} (${b.payment_method} • ${b.payment_status.toUpperCase()})</strong>
        </div>
      </div>
      <div id="cust-notif-wrap">
        ${emailHtml}
        ${renderNotifBox("Hindi WhatsApp", waN, b.id, "whatsapp")}
      </div>
      <div class="flex gap-1 mt-2" style="justify-content:flex-end;">
        <a href="/bill/${b.customer_id}" target="_blank" class="btn btn-outline btn-sm">Print Bill</a>
        <button type="button" class="btn btn-primary btn-sm" onclick="Dharti.closeModal('confirm-modal')">Done</button>
      </div>
    `;
    body.querySelectorAll("[data-cust-retry]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const r = await Dharti.api(`/api/bookings/${btn.dataset.bk}/notifications/${btn.dataset.custRetry}/retry`, { method: "POST" });
          Dharti.toast(r.message, r.notification.delivery_status === "sent" ? "success" : "info");
          const fresh = await Dharti.api(`/api/bookings/${btn.dataset.bk}/notifications`);
          showConfirmationModal(b, fresh.notifications);
        } catch (err) {
          Dharti.toast(err.message, "error");
        }
      });
    });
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
      Dharti.paginateTable(wrap, data.bookings, (rows) => `<table>
        <thead><tr>
          <th>Code</th><th>Date &amp; Slot</th><th>Machine &amp; Operator</th><th>Crop / Qty</th>
          <th class="num">Total</th><th class="num">Due</th><th>Payment</th><th>Status</th><th>Actions</th>
        </tr></thead>
        <tbody>
          ${rows.map((b) => `<tr>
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
      </table>`, 10);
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
      await Promise.all([loadMyBookings(), loadMyBill()]);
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
        <div class="flex-between mb-2" style="flex-wrap:wrap;gap:10px;">
          <div>
            <h2 style="margin:0;color:var(--primary);">Consolidated Farmer Statement</h2>
            <p class="muted" style="margin:2px 0 0;">${Dharti.esc(bill.customer.name)} • ${Dharti.esc(bill.customer.phone)}${bill.customer.email ? ` • ${Dharti.esc(bill.customer.email)}` : ""} • ${Dharti.esc(bill.customer.village_name || "")}</p>
          </div>
          <div class="flex gap-1" style="flex-wrap:wrap;align-items:center;">
            <input id="cust-bill-email" type="email" value="${Dharti.esc(bill.customer.email || "")}" placeholder="Email ID for bill" style="width:200px;" />
            <button type="button" class="btn btn-accent btn-sm" onclick="sendMyBillEmail(${bill.customer.id})">Send Bill to Email</button>
            <a href="/bill/${bill.customer.id}" target="_blank" class="btn btn-primary btn-sm">Open Printable Bill</a>
          </div>
        </div>

        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-label">Jobs</div><div class="kpi-value">${s.job_count}</div><div class="kpi-sub">${s.total_acres} ac • ${s.total_hours} hr • ${s.total_days} day</div></div>
          <div class="kpi-card"><div class="kpi-label">Bill Amt (Rental)</div><div class="kpi-value">${Dharti.inr(s.total_subtotal)}</div><div class="kpi-sub">+ Deposit: ${Dharti.inr(s.total_deposit)}</div></div>
          <div class="kpi-card"><div class="kpi-label">Total Bill (incl. Dep.)</div><div class="kpi-value">${Dharti.inr(s.total_billed)}</div><div class="kpi-sub">Rental + Deposit</div></div>
          <div class="kpi-card green"><div class="kpi-label">Total Paid</div><div class="kpi-value">${Dharti.inr(s.total_paid)}</div><div class="kpi-sub">UPI / COD received</div></div>
          <div class="kpi-card ${s.balance_due > 0 ? "red" : "green"}"><div class="kpi-label">Balance Due</div><div class="kpi-value">${Dharti.inr(s.balance_due)}</div><div class="kpi-sub">${s.unpaid_count} pending job(s)</div></div>
        </div>

        <div class="table-wrap" id="my-bill-table-wrap"></div>
      `;
      Dharti.paginateTable(document.getElementById("my-bill-table-wrap"), bill.items, (rows) => `<table>
            <thead><tr>
              <th>Booking</th><th>Date</th><th>Machine</th><th>Crop</th>
              <th class="num">Acres</th><th class="num">Hours</th><th class="num">Days</th>
              <th class="num">Rate</th><th class="num">Bill Amt</th><th class="num">Deposit</th><th class="num">Total Bill</th>
              <th class="num">Paid</th><th class="num">Due</th><th>Status</th>
            </tr></thead>
            <tbody>
              ${rows.map((it) => `<tr>
                <td><strong>${Dharti.esc(it.booking_code)}</strong></td>
                <td>${Dharti.fmtDate(it.booking_date)}</td>
                <td>${Dharti.esc(it.service_name_en)} (${Dharti.esc(it.unit_code)})</td>
                <td>${Dharti.esc(it.crop)}</td>
                <td class="num">${it.acres_logged || "—"}</td>
                <td class="num">${it.hours_logged || "—"}</td>
                <td class="num">${it.days_logged || "—"}</td>
                <td class="num">${Dharti.inr(it.rate)}/${it.billing_unit}</td>
                <td class="num">${Dharti.inr(it.subtotal)}</td>
                <td class="num">${Dharti.inr(it.deposit_amount)}</td>
                <td class="num"><strong>${Dharti.inr(it.total_amount)}</strong></td>
                <td class="num">${Dharti.inr(it.paid_amount)}</td>
                <td class="num" style="color:${it.due_amount > 0 ? "var(--red)" : "var(--green)"};font-weight:700;">${Dharti.inr(it.due_amount)}</td>
                <td>${Dharti.statusBadge(it.payment_status)}</td>
              </tr>`).join("") || `<tr><td colspan="14" class="empty-state">No jobs billed yet.</td></tr>`}
            </tbody>
          </table>`, 10);
    } catch (err) {
      wrap.innerHTML = `<div class="empty-state">${Dharti.esc(err.message)}</div>`;
    }
  }

  window.sendMyBillEmail = async function (customerId) {
    const emailEl = document.getElementById("cust-bill-email");
    const email = emailEl ? emailEl.value.trim() : "";
    try {
      const res = await Dharti.api(`/api/bills/${customerId}/send-email`, {
        method: "POST",
        body: { email },
      });
      Dharti.toast(res.message, "success");
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  async function init() {
    populateStartTimes();
    const meta = await Dharti.api("/api/meta");
    state.meta = meta;

    // Populate 40 villages
    els.village.innerHTML = meta.villages.map((v) => {
      const sel = window.CURRENT_USER.village_id === v.id ? "selected" : "";
      return `<option value="${v.id}" ${sel}>${Dharti.esc(v.name)} (${Dharti.esc(v.tehsil)})</option>`;
    }).join("");

    // Populate services combobox (click to open dropdown + type to filter)
    meta.services.forEach((s) => { state.servicesMap[s.code] = s; });
    serviceCombo = createCombo({
      inputEl: els.serviceSearch,
      hiddenEl: els.service,
      menuEl: document.getElementById("b-service-menu"),
      onSelect: () => {
        state.preferredMachineId = null;
        updateServiceFields();
        scheduleCheck();
      },
    });
    serviceCombo.setItems(meta.services.map((s) => ({
      value: s.code,
      label: `${s.name_en} — ${Dharti.inr(s.rate)} / ${s.pricing_unit} (${s.name_hi})`,
      search: `${s.name_en} ${s.name_hi} ${s.code} ${s.pricing_unit} ${s.rate}`,
    })));
    if (meta.services.length) serviceCombo.setValue(meta.services[0].code);

    const today = todayIsoLocal();
    els.date.min = today;
    els.date.value = today;

    // Pre-fill from query params (clamp past dates to today)
    const qp = new URLSearchParams(window.location.search);
    if (qp.get("service") && state.servicesMap[qp.get("service")]) serviceCombo.setValue(qp.get("service"));
    if (qp.get("date")) {
      els.date.value = qp.get("date") < today ? today : qp.get("date");
    }
    populateStartTimes(qp.get("time") || "08:00");
    if (qp.get("tool_category")) els.toolCat.value = qp.get("tool_category");
    if (qp.get("machine_id")) state.preferredMachineId = Number(qp.get("machine_id")) || null;

    updateServiceFields();

    // Wire events
    els.date.addEventListener("change", () => {
      const minDate = todayIsoLocal();
      els.date.min = minDate;
      if (els.date.value && els.date.value < minDate) {
        els.date.value = minDate;
        Dharti.toast("Past dates cannot be booked. Date set to today.", "error");
      }
      populateStartTimes();
      scheduleCheck();
    });
    els.acres.addEventListener("input", () => {
      const svc = currentService();
      if (svc && svc.pricing_unit === "acre") els.qty.value = els.acres.value;
      scheduleCheck();
    });
    [els.startTime, els.days, els.hours, els.qty, els.toolCat].forEach((el) => {
      el.addEventListener("change", scheduleCheck);
      el.addEventListener("input", scheduleCheck);
    });
    document.querySelectorAll('input[name="payment_method"]').forEach((r) => {
      r.addEventListener("change", () => updateUpiBox(state.lastCheck));
    });
    document.getElementById("booking-form").addEventListener("submit", submitBooking);

    await Promise.all([runAvailabilityCheck(), loadMyBookings(), loadMyBill()]);
  }

  init().catch((err) => Dharti.toast(err.message, "error"));
})();
