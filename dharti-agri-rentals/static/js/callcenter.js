/* Integrated Call Center Frontend — Dharti Agri Rentals */

(function () {
  Dharti.initTabs();

  const state = {
    meta: null,
    servicesByCode: {},
    bookings: [],
    calls: [],
    smsMessages: [],
    waitingQueue: [],
    connectedQueue: [],
    recentMissed: [],
    activeCall: null,
    activeTwilioCall: null,
    isMuted: false,
    twilioDevice: null,
    twilioCallsBySid: new Map(),
    lastSmsSourceLang: "Malayalam",
  };

  // ---------------------------------------------------------------------------
  // Helpers
  // ---------------------------------------------------------------------------

  function todayISO() {
    return (state.meta && state.meta.today) || new Date().toISOString().slice(0, 10);
  }

  function ordinal(i) {
    const n = i + 1;
    const mod100 = n % 100;
    if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
    return `${n}${{ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th"}`;
  }

  function fmtMMSS(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  function fmtTime(iso) {
    if (!iso) return "—";
    const dt = new Date(String(iso).replace(" ", "T"));
    if (Number.isNaN(dt.getTime())) return iso;
    return dt.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }

  function elapsedFrom(iso) {
    if (!iso) return 0;
    const dt = new Date(String(iso).replace(" ", "T"));
    if (Number.isNaN(dt.getTime())) return 0;
    return Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
  }

  function callStatusBadge(status) {
    const map = {
      ringing: ["badge-amber", "Waiting"],
      in_progress: ["badge-blue", "Connected"],
      completed: ["badge-green", "Completed"],
      missed: ["badge-red", "Missed"],
      rejected: ["badge-red", "Rejected"],
      no_answer: ["badge-red", "No Answer"],
      busy: ["badge-amber", "Busy"],
      failed: ["badge-red", "Failed"],
      callback_requested: ["badge-amber", "Callback"],
    };
    const [cls, label] = map[status] || ["badge-slate", status || "Unknown"];
    return `<span class="badge ${cls}">${Dharti.esc(label)}</span>`;
  }

  function smsStatusBadge(status) {
    const map = {
      delivered: ["badge-green", "Delivered"],
      sent: ["badge-green", "Sent"],
      queued: ["badge-amber", "Queued"],
      failed: ["badge-red", "Failed"],
      undelivered: ["badge-red", "Undelivered"],
      not_sent: ["badge-slate", "Not Sent"],
    };
    const [cls, label] = map[status] || ["badge-slate", status || "Unknown"];
    return `<span class="badge ${cls}">${Dharti.esc(label)}</span>`;
  }

  function switchTab(tabId) {
    const btn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
    if (btn) btn.click();
  }

  document.querySelectorAll("[data-cc-tab]").forEach((el) => {
    el.addEventListener("click", () => switchTab(el.dataset.ccTab));
  });

  // ---------------------------------------------------------------------------
  // Load Reference Data (Shared Villages & Service Types)
  // ---------------------------------------------------------------------------

  async function loadMeta() {
    state.meta = await Dharti.api("/api/meta");
    state.servicesByCode = {};
    state.meta.services.forEach((s) => { state.servicesByCode[s.code] = s; });

    document.querySelectorAll(".cc-village-select").forEach((sel) => {
      sel.innerHTML = `<option value="">Select village...</option>` +
        state.meta.villages.map((v) => `<option value="${v.id}">${Dharti.esc(v.name)} (${Dharti.esc(v.tehsil)})</option>`).join("");
    });

    const svcSel = document.getElementById("cb-service");
    svcSel.innerHTML = state.meta.services.map((s) =>
      `<option value="${Dharti.esc(s.code)}">${Dharti.esc(s.name_en)} (${Dharti.esc(s.name_hi)}) — ₹${s.rate}/${s.pricing_unit}</option>`
    ).join("");

    const cbDate = document.getElementById("cb-date");
    const today = todayISO();
    cbDate.min = today;
    cbDate.value = today;
    syncCallcenterTimes();
    cbDate.addEventListener("change", () => {
      const minDate = todayISO();
      cbDate.min = minDate;
      if (cbDate.value && cbDate.value < minDate) {
        cbDate.value = minDate;
        Dharti.toast("Past dates cannot be booked. Date set to today.", "error");
      }
      syncCallcenterTimes();
    });
    syncServiceFields();
  }

  function syncCallcenterTimes() {
    const cbDate = document.getElementById("cb-date");
    const cbTime = document.getElementById("cb-time");
    if (!cbDate || !cbTime) return;
    const isToday = cbDate.value === todayISO();
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    let firstValid = null;
    Array.from(cbTime.options).forEach((opt) => {
      const [hh, mm] = opt.value.split(":").map(Number);
      const slotMin = hh * 60 + (mm || 0);
      const isPast = isToday && slotMin < nowMin;
      opt.disabled = isPast;
      opt.hidden = isPast;
      if (!isPast && !firstValid) firstValid = opt.value;
    });
    const curOpt = cbTime.options[cbTime.selectedIndex];
    if ((!curOpt || curOpt.disabled) && firstValid) {
      cbTime.value = firstValid;
    } else if (!firstValid && isToday) {
      const tom = new Date();
      tom.setDate(tom.getDate() + 1);
      cbDate.value = `${tom.getFullYear()}-${String(tom.getMonth() + 1).padStart(2, "0")}-${String(tom.getDate()).padStart(2, "0")}`;
      syncCallcenterTimes();
    }
  }

  function syncServiceFields() {
    const code = document.getElementById("cb-service").value;
    const svc = state.servicesByCode[code];
    if (!svc) return;
    const isDay = svc.pricing_unit === "day";
    document.getElementById("cb-tool-cat-wrap").classList.toggle("hidden", code !== "small_tools");
    document.getElementById("cb-time-wrap").classList.toggle("hidden", isDay);
    const labelMap = { hour: "Hours Required *", acre: "Acres to Cover *", day: "Rental Days *" };
    document.getElementById("cb-qty-label").textContent = labelMap[svc.pricing_unit] || "Quantity *";
  }

  document.getElementById("cb-service").addEventListener("change", syncServiceFields);

  // ---------------------------------------------------------------------------
  // Overview & Gateway Status
  // ---------------------------------------------------------------------------

  async function loadOverview() {
    const data = await Dharti.api("/api/callcenter/overview");
    const k = data.kpis;
    document.getElementById("cc-kpi-total").textContent = k.total_calls;
    document.getElementById("cc-kpi-incoming").textContent = `${k.incoming_calls} incoming`;
    document.getElementById("cc-kpi-answered").textContent = k.answered_calls;
    document.getElementById("cc-kpi-waiting").textContent = `${k.waiting_calls} waiting now`;
    document.getElementById("cc-kpi-missed").textContent = k.missed_calls;
    document.getElementById("cc-kpi-bookings").textContent = k.call_bookings;
    document.getElementById("cc-kpi-revenue").textContent = `${Dharti.inr(k.call_revenue)} total value`;
    document.getElementById("cc-kpi-sms").textContent = k.sms_sent;
    document.getElementById("cc-kpi-sms-fail").textContent = `${k.sms_failed} pending/failed`;

    // Telephony status
    const tel = data.telephony || {};
    const telBadge = document.getElementById("cc-telephony-badge");
    const telBtn = document.getElementById("cc-connect-voice");
    const telDetail = document.getElementById("cc-telephony-detail");
    if (tel.configured) {
      telBadge.className = "badge badge-green";
      telBadge.textContent = `Live Telephony: ${tel.business_number}`;
      telBtn.disabled = false;
      telDetail.textContent = `Twilio Voice configured (${tel.business_number}). Click "Connect Live Phone" to answer real farmer calls in your browser.`;
    } else {
      telBadge.className = "badge badge-amber";
      telBadge.textContent = "Telephony: Demo Mode";
      telBtn.disabled = true;
      telDetail.textContent = tel.sdk_installed
        ? `Live browser calling requires .env keys: ${(tel.missing || []).join(", ")}.`
        : "Install dependencies (pip install -r requirements.txt) and configure Twilio keys in .env for live calling.";
    }

    // SMS status
    const smsGw = data.sms_gateway || {};
    const smsBadge = document.getElementById("cc-sms-gateway-badge");
    if (smsGw.configured) {
      smsBadge.className = "badge badge-green";
      smsBadge.textContent = `Gateway: ${smsGw.label}`;
    } else {
      smsBadge.className = "badge badge-amber";
      smsBadge.textContent = "Gateway: Not Configured (No fake delivery)";
    }

    // Config notice
    const notices = [];
    if (!tel.configured) notices.push("Live Twilio calling is not configured yet (demo records are labeled DEMO).");
    if (!smsGw.configured) notices.push("Live SMS gateway is not configured yet — manual Call Center SMS sends record 'not_sent' honestly.");
    const banner = document.getElementById("cc-config-banner");
    if (notices.length) {
      banner.textContent = notices.join(" • ");
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }

    // Recent calls
    const rcWrap = document.getElementById("cc-recent-calls");
    if (!data.recent_calls.length) {
      rcWrap.innerHTML = `<div class="empty-state">No calls logged yet.</div>`;
    } else {
      rcWrap.innerHTML = data.recent_calls.map((c) => `
        <div class="cc-list-row">
          <div>
            <strong>${Dharti.esc(c.display_name || "Unknown Farmer")}</strong>
            ${c.is_simulated ? `<span class="badge badge-slate">DEMO</span>` : ""}
            <div class="field-hint">${Dharti.esc(c.caller_phone)} • ${fmtTime(c.created_at)}</div>
          </div>
          ${callStatusBadge(c.status)}
        </div>
      `).join("");
    }

    // Recent call-center bookings
    const rbWrap = document.getElementById("cc-recent-bookings");
    if (!data.recent_bookings.length) {
      rbWrap.innerHTML = `<div class="empty-state">No call-center bookings yet.</div>`;
    } else {
      rbWrap.innerHTML = data.recent_bookings.map((b) => `
        <div class="cc-list-row">
          <div>
            <strong>${Dharti.esc(b.booking_code)} • ${Dharti.esc(b.farmer_name)}</strong>
            <div class="field-hint">${Dharti.esc(b.service_name_en)} (${Dharti.esc(b.unit_code)}) • ${Dharti.fmtDate(b.booking_date)} • ${Dharti.inr(b.total_amount)}</div>
          </div>
          ${Dharti.statusBadge(b.status)}
        </div>
      `).join("");
    }
  }

  // ---------------------------------------------------------------------------
  // Twilio Browser Voice Connection
  // ---------------------------------------------------------------------------

  document.getElementById("cc-connect-voice").addEventListener("click", async () => {
    const btn = document.getElementById("cc-connect-voice");
    if (!window.Twilio || !window.Twilio.Device) {
      Dharti.toast("Twilio Voice SDK not loaded. Check internet connection.", "error");
      return;
    }
    try {
      btn.disabled = true;
      btn.textContent = "Connecting...";
      const tokenData = await Dharti.api("/api/telephony/token");
      if (state.twilioDevice) {
        state.twilioDevice.destroy();
        state.twilioDevice = null;
      }
      state.twilioDevice = new window.Twilio.Device(tokenData.token, {
        logLevel: 1,
        codecPreferences: ["opus", "pcmu"],
      });
      state.twilioDevice.on("registered", () => {
        btn.textContent = "Live Phone Connected";
        const badge = document.getElementById("cc-telephony-badge");
        badge.className = "badge badge-green";
        badge.textContent = `Connected: ${tokenData.business_number}`;
        Dharti.toast("Browser phone connected for incoming farmer calls.", "success");
      });
      state.twilioDevice.on("error", (err) => {
        btn.disabled = false;
        btn.textContent = "Reconnect Live Phone";
        Dharti.toast(`Twilio error: ${err.message}`, "error");
      });
      state.twilioDevice.on("incoming", (call) => {
        const sid = call.parameters.CallSid;
        if (sid) state.twilioCallsBySid.set(sid, call);
        call.on("cancel", () => {
          if (sid) state.twilioCallsBySid.delete(sid);
          pollLiveCalls();
          loadCallHistory();
        });
        call.on("disconnect", () => {
          if (sid) state.twilioCallsBySid.delete(sid);
          if (state.activeTwilioCall === call) clearActiveCall();
          pollLiveCalls();
          loadCallHistory();
        });
        pollLiveCalls();
      });
      await state.twilioDevice.register();
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Connect Live Phone";
      Dharti.toast(err.message, "error");
    }
  });

  // ---------------------------------------------------------------------------
  // Demo Call (Clearly Labeled Testing Only)
  // ---------------------------------------------------------------------------

  document.getElementById("cc-demo-call-btn").addEventListener("click", async () => {
    const samplePhones = ["9826111001", "9826111002", "9876543210"];
    const pick = samplePhones[Math.floor(Math.random() * samplePhones.length)];
    try {
      await Dharti.api("/api/callcenter/calls", {
        method: "POST",
        body: { phone: pick, direction: "inbound", status: "ringing", source: "demo", notes: "Demo test call" },
      });
      Dharti.toast(`Demo incoming call added (${pick}) — tagged DEMO.`, "info");
      await Promise.all([pollLiveCalls(), loadOverview(), loadCallHistory()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  // ---------------------------------------------------------------------------
  // Live Multi-Call FIFO Queue & Actions
  // ---------------------------------------------------------------------------

  function syncActiveUI() {
    const banner = document.getElementById("cc-active-banner");
    const sideWrap = document.getElementById("cc-side-active-wrap");
    if (!state.activeCall) {
      banner.classList.add("hidden");
      sideWrap.classList.add("hidden");
      return;
    }
    const c = state.activeCall;
    document.getElementById("cc-active-name").textContent = c.name;
    document.getElementById("cc-active-phone").textContent = c.phone;
    document.getElementById("cc-active-source").textContent = c.is_simulated ? "DEMO" : "LIVE";
    document.getElementById("cc-active-source").className = `badge ${c.is_simulated ? "badge-amber" : "badge-green"}`;
    document.getElementById("cc-side-active-name").textContent = c.name;
    document.getElementById("cc-side-active-phone").textContent = c.phone;

    const muteLabel = state.isMuted ? "Unmute" : "Mute";
    ["cc-banner-mute", "cc-side-mute"].forEach((id) => {
      const btn = document.getElementById(id);
      btn.textContent = muteLabel;
      btn.disabled = !state.activeTwilioCall;
    });

    banner.classList.remove("hidden");
    sideWrap.classList.remove("hidden");
    updateTimers();
  }

  function clearActiveCall() {
    state.activeCall = null;
    state.activeTwilioCall = null;
    state.isMuted = false;
    syncActiveUI();
  }

  async function acceptCall(call) {
    if (state.activeCall && state.activeCall.id !== call.id) {
      Dharti.toast(`End active call with ${state.activeCall.name} before accepting another.`, "error");
      return;
    }
    const twCall = call.call_sid ? state.twilioCallsBySid.get(call.call_sid) : null;
    if (twCall) {
      twCall.accept();
      state.activeTwilioCall = twCall;
    }
    await Dharti.api(`/api/callcenter/calls/${call.id}`, {
      method: "PATCH",
      body: { status: "in_progress" },
    });
    state.activeCall = {
      id: call.id,
      call_sid: call.call_sid,
      name: call.display_name || "Unknown Farmer",
      phone: call.caller_phone,
      is_simulated: Boolean(call.is_simulated),
      startedMs: Date.now(),
    };
    document.getElementById("cb-call-id").value = call.id;
    document.getElementById("cb-phone").value = call.caller_phone;
    if (call.display_name && call.display_name !== "Unknown Farmer") {
      document.getElementById("cb-name").value = call.display_name;
    }
    syncActiveUI();
    await Promise.all([pollLiveCalls(), loadOverview(), loadCallHistory()]);
  }

  async function rejectCall(call) {
    const twCall = call.call_sid ? state.twilioCallsBySid.get(call.call_sid) : null;
    if (twCall) {
      twCall.reject();
      state.twilioCallsBySid.delete(call.call_sid);
    }
    await Dharti.api(`/api/callcenter/calls/${call.id}`, {
      method: "PATCH",
      body: { status: "rejected" },
    });
    Dharti.toast(`Rejected call from ${call.caller_phone}`, "info");
    await Promise.all([pollLiveCalls(), loadOverview(), loadCallHistory()]);
  }

  async function endActiveCall() {
    if (!state.activeCall) return;
    const target = { ...state.activeCall };
    const duration = Math.max(0, Math.floor((Date.now() - target.startedMs) / 1000));
    if (state.activeTwilioCall) {
      state.activeTwilioCall.disconnect();
      if (target.call_sid) state.twilioCallsBySid.delete(target.call_sid);
    } else if (target.call_sid && !target.is_simulated) {
      await Dharti.api(`/api/telephony/calls/${encodeURIComponent(target.call_sid)}/end`, { method: "POST" }).catch(() => {});
    }
    clearActiveCall();
    await Dharti.api(`/api/callcenter/calls/${target.id}`, {
      method: "PATCH",
      body: { status: "completed", duration_seconds: duration },
    });
    Dharti.toast(`Call ended (${fmtMMSS(duration)})`, "success");
    await Promise.all([pollLiveCalls(), loadOverview(), loadCallHistory()]);
  }

  function toggleMute() {
    if (!state.activeTwilioCall) return;
    state.isMuted = !state.isMuted;
    state.activeTwilioCall.mute(state.isMuted);
    syncActiveUI();
  }

  document.getElementById("cc-banner-mute").addEventListener("click", toggleMute);
  document.getElementById("cc-side-mute").addEventListener("click", toggleMute);
  document.getElementById("cc-banner-end").addEventListener("click", endActiveCall);
  document.getElementById("cc-side-end").addEventListener("click", endActiveCall);
  document.getElementById("cc-banner-lookup").addEventListener("click", () => {
    if (!state.activeCall) return;
    document.getElementById("cc-lookup-phone").value = state.activeCall.phone;
    switchTab("cc-farmers");
    lookupFarmer(state.activeCall.phone);
  });
  document.getElementById("cc-banner-book").addEventListener("click", () => {
    if (!state.activeCall) return;
    document.getElementById("cb-phone").value = state.activeCall.phone;
    document.getElementById("cb-call-id").value = state.activeCall.id;
    autofillBookingFarmer(state.activeCall.phone);
    switchTab("cc-booking");
  });

  function buildQueueCardHtml(call, idx) {
    return `
      <div class="cc-queue-card">
        <div class="cc-queue-top">
          <span class="cc-order-pill">${ordinal(idx)}</span>
          <div class="flex gap-1">
            ${call.is_simulated ? `<span class="badge badge-slate">DEMO</span>` : `<span class="badge badge-green">LIVE</span>`}
            ${callStatusBadge(call.status)}
          </div>
        </div>
        <div class="cc-caller-name">${Dharti.esc(call.display_name || "Unknown Farmer")}</div>
        <div class="cc-caller-phone">${Dharti.esc(call.caller_phone)}</div>
        <div class="cc-queue-meta">
          <span>Arrived ${fmtTime(call.created_at)}</span>
          <span class="cc-wait-time" data-created="${Dharti.esc(call.created_at)}">Wait ${fmtMMSS(elapsedFrom(call.created_at))}</span>
        </div>
        <div class="cc-side-btn-grid">
          <button type="button" class="btn btn-primary btn-sm" data-accept="${call.id}">Accept</button>
          <button type="button" class="btn btn-danger btn-sm" data-reject="${call.id}">Reject</button>
        </div>
      </div>
    `;
  }

  function bindQueueButtons(container) {
    container.querySelectorAll("[data-accept]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const call = state.waitingQueue.find((c) => c.id === Number(btn.dataset.accept));
        if (call) acceptCall(call);
      });
    });
    container.querySelectorAll("[data-reject]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const call = state.waitingQueue.find((c) => c.id === Number(btn.dataset.reject));
        if (call) rejectCall(call);
      });
    });
  }

  function renderQueue() {
    document.getElementById("cc-side-count").textContent = state.waitingQueue.length;
    document.getElementById("cc-waiting-count-main").textContent = `${state.waitingQueue.length} waiting`;

    const sideWaiting = document.getElementById("cc-side-waiting");
    const mainWaiting = document.getElementById("cc-incoming-list");
    if (!state.waitingQueue.length) {
      sideWaiting.innerHTML = `<div class="cc-side-empty">No waiting farmer calls.</div>`;
      mainWaiting.innerHTML = `<div class="empty-state">No waiting calls right now.</div>`;
    } else {
      const html = state.waitingQueue.map((c, i) => buildQueueCardHtml(c, i)).join("");
      sideWaiting.innerHTML = html;
      mainWaiting.innerHTML = html;
      bindQueueButtons(sideWaiting);
      bindQueueButtons(mainWaiting);
    }

    const sideMissed = document.getElementById("cc-side-missed");
    if (!state.recentMissed.length) {
      sideMissed.innerHTML = `<div class="cc-side-empty">No missed or rejected calls.</div>`;
    } else {
      sideMissed.innerHTML = state.recentMissed.map((c) => `
        <div class="cc-missed-card">
          <div>
            <strong>${Dharti.esc(c.display_name || "Unknown Farmer")}</strong>
            <span class="field-hint">${Dharti.esc(c.caller_phone)}</span>
          </div>
          <button type="button" class="btn btn-outline btn-sm" data-callback="${Dharti.esc(c.caller_phone)}" data-cb-name="${Dharti.esc(c.display_name || "")}">Callback</button>
        </div>
      `).join("");
      sideMissed.querySelectorAll("[data-callback]").forEach((btn) => {
        btn.addEventListener("click", () => logCallback(btn.dataset.callback, btn.dataset.cbName));
      });
    }
  }

  async function logCallback(phone, name) {
    try {
      await Dharti.api("/api/callcenter/calls", {
        method: "POST",
        body: {
          phone,
          caller_name: name || "Unknown Farmer",
          direction: "outbound",
          status: "completed",
          source: "demo",
          notes: "Callback initiated from Call Center",
        },
      });
      Dharti.toast(`Callback logged for ${phone}`, "success");
      await Promise.all([loadOverview(), loadCallHistory(), pollLiveCalls()]);
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  }

  function updateTimers() {
    if (state.activeCall) {
      const label = fmtMMSS((Date.now() - state.activeCall.startedMs) / 1000);
      document.getElementById("cc-active-timer").textContent = label;
      document.getElementById("cc-side-active-timer").textContent = label;
    }
    document.querySelectorAll("[data-created]").forEach((el) => {
      el.textContent = `Wait ${fmtMMSS(elapsedFrom(el.dataset.created))}`;
    });
  }

  async function pollLiveCalls() {
    try {
      const data = await Dharti.api("/api/callcenter/calls/live");
      state.waitingQueue = data.waiting_calls || [];
      state.connectedQueue = data.connected_calls || [];
      state.recentMissed = data.recent_missed_calls || [];

      if (!state.activeCall && state.connectedQueue.length > 0) {
        const c = state.connectedQueue[0];
        const started = c.answered_at ? new Date(String(c.answered_at).replace(" ", "T")).getTime() : Date.now();
        state.activeCall = {
          id: c.id,
          call_sid: c.call_sid,
          name: c.display_name || "Unknown Farmer",
          phone: c.caller_phone,
          is_simulated: Boolean(c.is_simulated),
          startedMs: Number.isNaN(started) ? Date.now() : started,
        };
        syncActiveUI();
      } else if (state.activeCall && !state.connectedQueue.some((c) => c.id === state.activeCall.id)) {
        clearActiveCall();
      }
      renderQueue();
    } catch (_) {}
  }

  // ---------------------------------------------------------------------------
  // Call History
  // ---------------------------------------------------------------------------

  async function loadCallHistory() {
    const q = document.getElementById("ch-q").value.trim();
    const status = document.getElementById("ch-status").value;
    const dir = document.getElementById("ch-dir").value;
    const params = new URLSearchParams({ status, direction: dir });
    if (q) params.set("q", q);
    const data = await Dharti.api(`/api/callcenter/calls?${params.toString()}`);
    state.calls = data.calls || [];
    const wrap = document.getElementById("cc-history-wrap");
    if (!state.calls.length) {
      wrap.innerHTML = `<div class="empty-state">No call records match your filters.</div>`;
      return;
    }
    Dharti.paginateTable(wrap, state.calls, (pageRows) => `<table>
      <thead><tr><th>Farmer</th><th>Phone</th><th>Direction</th><th>Status</th><th>Duration</th><th>Booking</th><th>Time</th><th>Action</th></tr></thead>
      <tbody>
        ${pageRows.map((c) => `<tr>
          <td><strong>${Dharti.esc(c.display_name || "Unknown Farmer")}</strong>${c.is_simulated ? ` <span class="badge badge-slate">DEMO</span>` : ""}</td>
          <td>${Dharti.esc(c.caller_phone)}</td>
          <td>${c.direction === "outbound" ? "Outbound" : "Inbound"}</td>
          <td>${callStatusBadge(c.status)}</td>
          <td>${c.duration_seconds ? fmtMMSS(c.duration_seconds) : "—"}</td>
          <td>${c.booking_code ? `<strong>${Dharti.esc(c.booking_code)}</strong>` : "—"}</td>
          <td>${Dharti.esc(c.created_at || "—")}</td>
          <td>
            ${["missed", "rejected", "no_answer", "callback_requested"].includes(c.status)
              ? `<button class="btn btn-outline btn-sm" data-hist-cb="${Dharti.esc(c.caller_phone)}" data-hist-name="${Dharti.esc(c.display_name || "")}">Callback</button>`
              : `<button class="btn btn-ghost btn-sm" data-hist-lookup="${Dharti.esc(c.caller_phone)}">Lookup</button>`}
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
    if (!wrap.dataset.delegated) {
      wrap.dataset.delegated = "1";
      wrap.addEventListener("click", (e) => {
        const cbBtn = e.target.closest("[data-hist-cb]");
        if (cbBtn) return logCallback(cbBtn.dataset.histCb, cbBtn.dataset.histName);
        const lkBtn = e.target.closest("[data-hist-lookup]");
        if (lkBtn) {
          document.getElementById("cc-lookup-phone").value = lkBtn.dataset.histLookup;
          switchTab("cc-farmers");
          lookupFarmer(lkBtn.dataset.histLookup);
        }
      });
    }
  }

  ["ch-q", "ch-status", "ch-dir"].forEach((id) => {
    document.getElementById(id).addEventListener("input", loadCallHistory);
    document.getElementById(id).addEventListener("change", loadCallHistory);
  });

  // ---------------------------------------------------------------------------
  // Farmer Lookup & Shared DB Registration
  // ---------------------------------------------------------------------------

  async function lookupFarmer(phone) {
    const out = document.getElementById("cc-lookup-result");
    try {
      const data = await Dharti.api(`/api/callcenter/farmers/lookup?phone=${encodeURIComponent(phone)}`);
      if (!data.found) {
        document.getElementById("cf-phone").value = data.phone;
        out.innerHTML = `<div class="alert alert-warning">No farmer found for <strong>${Dharti.esc(data.phone)}</strong>. Use the form on the right to register them in the shared database.</div>`;
        return;
      }
      const f = data.farmer;
      document.getElementById("cf-name").value = f.name || "";
      document.getElementById("cf-phone").value = f.phone || "";
      document.getElementById("cf-village").value = f.village_id || "";
      document.getElementById("cf-address").value = f.address || "";
      document.getElementById("cf-district").value = f.district || "";
      document.getElementById("cf-panchayat").value = f.panchayat || "";
      document.getElementById("cf-pin").value = f.pin_code || "";
      document.getElementById("cf-lang").value = f.preferred_language || "Malayalam";

      out.innerHTML = `
        <div class="cc-farmer-profile">
          <h3>${Dharti.esc(f.name)}</h3>
          <div><strong>Phone:</strong> ${Dharti.esc(f.phone)} • <strong>Village:</strong> ${Dharti.esc(f.village_name || "—")}</div>
          <div class="field-hint">${Dharti.esc([f.address, f.panchayat, f.district, f.pin_code].filter(Boolean).join(", ") || "No street address saved yet.")}</div>
          <div class="flex gap-1 mt-1">
            <button type="button" class="btn btn-primary btn-sm" id="cc-found-book-btn">+ Book Equipment</button>
            <a href="/bill/${f.id}" target="_blank" class="btn btn-outline btn-sm">Open Bill</a>
          </div>
        </div>
        <div class="field-hint" style="font-weight:700;margin-bottom:6px;">Recent Bookings (${data.bookings.length})</div>
        ${data.bookings.length
          ? data.bookings.slice(0, 6).map((b) => `
            <div class="cc-list-row">
              <div><strong>${Dharti.esc(b.booking_code)}</strong> — ${Dharti.esc(b.service_name_en)}<div class="field-hint">${Dharti.fmtDate(b.booking_date)} • ${Dharti.inr(b.total_amount)}</div></div>
              ${Dharti.statusBadge(b.status)}
            </div>`).join("")
          : `<div class="field-hint">No bookings yet.</div>`}
      `;
      document.getElementById("cc-found-book-btn").addEventListener("click", () => {
        document.getElementById("cb-phone").value = f.phone;
        document.getElementById("cb-name").value = f.name;
        document.getElementById("cb-village").value = f.village_id || "";
        document.getElementById("cb-address").value = f.address || "";
        document.getElementById("cb-district").value = f.district || "";
        document.getElementById("cb-panchayat").value = f.panchayat || "";
        document.getElementById("cb-pin").value = f.pin_code || "";
        switchTab("cc-booking");
      });
    } catch (err) {
      out.innerHTML = `<div class="alert alert-error">${Dharti.esc(err.message)}</div>`;
    }
  }

  document.getElementById("cc-lookup-form").addEventListener("submit", (e) => {
    e.preventDefault();
    lookupFarmer(document.getElementById("cc-lookup-phone").value.trim());
  });

  document.getElementById("cc-farmer-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await Dharti.api("/api/callcenter/farmers", {
        method: "POST",
        body: {
          name: document.getElementById("cf-name").value.trim(),
          phone: document.getElementById("cf-phone").value.trim(),
          village_id: document.getElementById("cf-village").value,
          address: document.getElementById("cf-address").value.trim(),
          district: document.getElementById("cf-district").value.trim(),
          panchayat: document.getElementById("cf-panchayat").value.trim(),
          pin_code: document.getElementById("cf-pin").value.trim(),
          preferred_language: document.getElementById("cf-lang").value,
        },
      });
      Dharti.toast(res.message, "success");
      lookupFarmer(res.farmer.phone);
      pollLiveCalls();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  // ---------------------------------------------------------------------------
  // Booking Form (Uses existing /api/availability/check pricing engine!)
  // ---------------------------------------------------------------------------

  async function autofillBookingFarmer(phone) {
    if (!phone) return;
    try {
      const data = await Dharti.api(`/api/callcenter/farmers/lookup?phone=${encodeURIComponent(phone)}`);
      if (data.found && data.farmer) {
        const f = data.farmer;
        document.getElementById("cb-name").value = f.name || "";
        document.getElementById("cb-village").value = f.village_id || "";
        document.getElementById("cb-address").value = f.address || "";
        document.getElementById("cb-district").value = f.district || "";
        document.getElementById("cb-panchayat").value = f.panchayat || "";
        document.getElementById("cb-pin").value = f.pin_code || "";
        Dharti.toast(`Loaded farmer profile: ${f.name}`, "info");
      } else {
        Dharti.toast("New number — fill details to auto-register farmer on booking.", "info");
      }
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  }

  document.getElementById("cb-autofill-btn").addEventListener("click", () => {
    autofillBookingFarmer(document.getElementById("cb-phone").value.trim());
  });

  document.getElementById("cb-check-btn").addEventListener("click", async () => {
    const box = document.getElementById("cb-availability-box");
    const serviceCode = document.getElementById("cb-service").value;
    try {
      const res = await Dharti.api("/api/availability/check", {
        method: "POST",
        body: {
          service_code: serviceCode,
          booking_date: document.getElementById("cb-date").value,
          start_time: document.getElementById("cb-time").value,
          quantity: Number(document.getElementById("cb-qty").value),
          tool_category: serviceCode === "small_tools" ? document.getElementById("cb-tool-cat").value : null,
        },
      });
      if (!res.available) {
        box.className = "cc-price-box err";
        box.innerHTML = `<strong>Slot Unavailable:</strong> ${Dharti.esc(res.reason)}`;
        return;
      }
      const p = res.pricing;
      box.className = "cc-price-box ok";
      box.innerHTML = `
        <strong>Available!</strong> Machine: <code>${Dharti.esc(res.selected_machine.unit_code)}</code>
        ${res.selected_tractor ? ` + Tractor <code>${Dharti.esc(res.selected_tractor.unit_code)}</code>` : ""}
        ${res.selected_operator ? ` • Operator: ${Dharti.esc(res.selected_operator.name)}` : ""}
        <div class="cc-price-grid">
          <div><span>Schedule</span><strong>${Dharti.fmtDate(res.booking_date)}${res.end_date !== res.booking_date ? ` → ${Dharti.fmtDate(res.end_date)}` : ` (${res.start_time}–${res.end_time})`}</strong></div>
          <div><span>Rate</span><strong>${Dharti.inr(p.rate)} / ${p.billing_unit}</strong></div>
          <div><span>Subtotal</span><strong>${Dharti.inr(p.subtotal)}</strong></div>
          ${p.deposit_amount > 0 ? `<div><span>Deposit</span><strong>${Dharti.inr(p.deposit_amount)}</strong></div>` : ""}
          <div><span>Total Payable</span><strong>${Dharti.inr(p.total_amount)}</strong></div>
        </div>
      `;
    } catch (err) {
      box.className = "cc-price-box err";
      box.textContent = err.message;
    }
  });

  document.getElementById("cc-booking-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const serviceCode = document.getElementById("cb-service").value;
    try {
      const res = await Dharti.api("/api/callcenter/bookings", {
        method: "POST",
        body: {
          call_id: document.getElementById("cb-call-id").value || null,
          farmer_phone: document.getElementById("cb-phone").value.trim(),
          farmer_name: document.getElementById("cb-name").value.trim(),
          address: document.getElementById("cb-address").value.trim(),
          village_id: document.getElementById("cb-village").value,
          district: document.getElementById("cb-district").value.trim(),
          panchayat: document.getElementById("cb-panchayat").value.trim(),
          pin_code: document.getElementById("cb-pin").value.trim(),
          service_code: serviceCode,
          tool_category: serviceCode === "small_tools" ? document.getElementById("cb-tool-cat").value : null,
          crop: document.getElementById("cb-crop").value,
          booking_date: document.getElementById("cb-date").value,
          start_time: document.getElementById("cb-time").value,
          quantity: Number(document.getElementById("cb-qty").value),
          land_acres: Number(document.getElementById("cb-acres").value || 0),
          payment_method: document.getElementById("cb-payment").value,
          field_notes: document.getElementById("cb-notes").value.trim(),
          sms_consent: Boolean(document.getElementById("cb-sms-consent")?.checked),
          whatsapp_consent: Boolean(document.getElementById("cb-wa-consent")?.checked),
        },
      });
      Dharti.toast(res.message, "success");
      await Promise.all([loadBookings(), loadOverview(), loadSms(), loadCallHistory()]);

      renderDualNotifications(res.booking, res.notifications);

      // Preload Hindi SMS preview
      const prev = res.sms_preview;
      document.getElementById("cs-booking").value = String(prev.booking_id);
      document.getElementById("cs-phone").value = prev.phone;
      document.getElementById("cs-message").value = prev.message_hindi;
      document.getElementById("cs-feedback").textContent = `Source detected: ${prev.source_language} → Hindi`;
      switchTab("cc-sms");
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  });

  // ---------------------------------------------------------------------------
  // Bookings List (Shared table)
  // ---------------------------------------------------------------------------

  async function loadBookings() {
    const q = document.getElementById("cbk-q").value.trim();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    const data = await Dharti.api(`/api/bookings?${params.toString()}`);
    state.bookings = data.bookings || [];
    renderBookings();
    populateSmsBookingSelect();
  }

  function renderBookings() {
    const sourceFilter = document.getElementById("cbk-source").value;
    const rows = state.bookings.filter((b) => {
      const src = b.source || "web";
      return sourceFilter === "all" || src === sourceFilter;
    });
    const wrap = document.getElementById("cc-bookings-wrap");
    if (!rows.length) {
      wrap.innerHTML = `<div class="empty-state">No bookings found.</div>`;
      return;
    }
    Dharti.paginateTable(wrap, rows, (pageRows) => `<table>
      <thead><tr><th>Code</th><th>Source</th><th>Farmer &amp; Village</th><th>Equipment</th><th>Schedule</th><th class="num">Total</th><th>Status</th><th>Actions</th></tr></thead>
      <tbody>
        ${pageRows.map((b) => `<tr>
          <td><strong>${Dharti.esc(b.booking_code)}</strong></td>
          <td><span class="badge ${b.source === "callcenter" ? "badge-blue" : "badge-slate"}">${b.source === "callcenter" ? "Call Center" : "Web"}</span></td>
          <td><strong>${Dharti.esc(b.farmer_name)}</strong><br><span class="field-hint">${Dharti.esc(b.farmer_phone)} • ${Dharti.esc(b.village_name)}</span></td>
          <td>${Dharti.esc(b.service_name_en)}<br><span class="field-hint">${Dharti.esc(b.unit_code)}</span></td>
          <td>${Dharti.fmtDate(b.booking_date)}<br><span class="field-hint">${b.billing_unit === "day" ? `to ${Dharti.fmtDate(b.end_date)}` : `${b.start_time}–${b.end_time}`}</span></td>
          <td class="num"><strong>${Dharti.inr(b.total_amount)}</strong></td>
          <td>${Dharti.statusBadge(b.status)}</td>
          <td>
            <div class="flex gap-1">
              <button class="btn btn-outline btn-sm" data-sms-bk="${b.id}">Hindi SMS</button>
              <a href="/bill/${b.customer_id}" target="_blank" class="btn btn-ghost btn-sm">Bill</a>
            </div>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
    if (!wrap.dataset.delegated) {
      wrap.dataset.delegated = "1";
      wrap.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-sms-bk]");
        if (btn) previewSmsForBooking(Number(btn.dataset.smsBk), true);
      });
    }
  }

  document.getElementById("cbk-q").addEventListener("input", loadBookings);
  document.getElementById("cbk-source").addEventListener("change", renderBookings);

  function dualNotifBadge(status) {
    const map = {
      delivered: ["badge-green", "Delivered"],
      read: ["badge-green", "Read"],
      sent: ["badge-green", "Sent"],
      queued: ["badge-amber", "Queued"],
      failed: ["badge-red", "Failed"],
      undelivered: ["badge-red", "Undelivered"],
      not_sent: ["badge-slate", "Not sent"],
      skipped_no_consent: ["badge-slate", "Not sent (No Consent)"],
    };
    const [cls, label] = map[status] || ["badge-slate", status || "Not sent"];
    return `<span class="badge ${cls}">${Dharti.esc(label)}</span>`;
  }

  function renderDualNotifications(booking, notifications) {
    const card = document.getElementById("cc-dual-notif-card");
    const grid = document.getElementById("cc-dual-notif-grid");
    const phoneEl = document.getElementById("cc-dual-phone");
    if (!card || !grid || !notifications) return;

    card.classList.remove("hidden");
    phoneEl.textContent = `${booking.booking_code} • ${booking.farmer_phone}`;

    const channels = [
      { key: "sms", title: "SMS Confirmation (Hindi)" },
      { key: "whatsapp", title: "WhatsApp Confirmation (Hindi)" },
    ];

    grid.innerHTML = channels.map(({ key, title }) => {
      const n = notifications[key];
      if (!n) {
        return `<div class="cc-price-box"><strong>${title}</strong><div class="field-hint">Not created</div></div>`;
      }
      const canRetry = ["failed", "undelivered", "not_sent"].includes(n.delivery_status);
      return `
        <div class="cc-price-box" style="display:flex;flex-direction:column;gap:8px;">
          <div class="flex-between" style="gap:8px;">
            <strong>${Dharti.esc(title)}</strong>
            ${dualNotifBadge(n.delivery_status)}
          </div>
          <div class="field-hint">Phone: ${Dharti.esc(n.phone)} • Provider: ${Dharti.esc(n.provider)}</div>
          ${n.error_details ? `<div class="field-hint" style="color:var(--red);">${Dharti.esc(n.error_details)}</div>` : ""}
          <div class="sms-bubble hindi-text" style="font-size:0.8rem;margin:0;">${Dharti.esc(n.message_hindi)}</div>
          ${canRetry
            ? `<div><button type="button" class="btn btn-outline btn-sm" data-cc-retry="${key}" data-bk="${booking.id}">Retry ${key.toUpperCase()}</button></div>`
            : ""}
        </div>`;
    }).join("");

    grid.querySelectorAll("[data-cc-retry]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const r = await Dharti.api(`/api/bookings/${btn.dataset.bk}/notifications/${btn.dataset.ccRetry}/retry`, { method: "POST" });
          Dharti.toast(r.message, ["sent", "delivered", "read"].includes(r.notification.delivery_status) ? "success" : "info");
          const fresh = await Dharti.api(`/api/bookings/${btn.dataset.bk}/notifications`);
          renderDualNotifications(booking, fresh.notifications);
          await loadSms();
        } catch (err) {
          Dharti.toast(err.message, "error");
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  // ---------------------------------------------------------------------------
  // Hindi SMS Preview, Approval, History & Resend
  // ---------------------------------------------------------------------------

  function populateSmsBookingSelect() {
    const sel = document.getElementById("cs-booking");
    const prev = sel.value;
    sel.innerHTML = `<option value="">— Select booking —</option>` +
      state.bookings.slice(0, 60).map((b) =>
        `<option value="${b.id}">${Dharti.esc(b.booking_code)} — ${Dharti.esc(b.farmer_name)} (${Dharti.esc(b.farmer_phone)})</option>`
      ).join("");
    if (prev) sel.value = prev;
  }

  async function previewSmsForBooking(bookingId, goTab = false) {
    try {
      const res = await Dharti.api("/api/callcenter/sms/preview", {
        method: "POST",
        body: { booking_id: bookingId },
      });
      state.lastSmsSourceLang = res.source_language || "English/Hindi";
      document.getElementById("cs-booking").value = String(res.booking_id);
      document.getElementById("cs-phone").value = res.phone;
      document.getElementById("cs-message").value = res.message_hindi;
      document.getElementById("cs-feedback").textContent = `Preview ready (${state.lastSmsSourceLang} → Hindi)`;
      if (goTab) switchTab("cc-sms");
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  }

  document.getElementById("cs-booking").addEventListener("change", (e) => {
    if (e.target.value) previewSmsForBooking(Number(e.target.value));
  });

  document.getElementById("cs-regen-btn").addEventListener("click", () => {
    const id = document.getElementById("cs-booking").value;
    if (id) previewSmsForBooking(Number(id));
  });

  document.getElementById("cs-send-btn").addEventListener("click", async () => {
    const btn = document.getElementById("cs-send-btn");
    const bookingId = document.getElementById("cs-booking").value;
    const msg = document.getElementById("cs-message").value.trim();
    if (!msg) {
      Dharti.toast("SMS message cannot be empty.", "error");
      return;
    }
    btn.disabled = true;
    try {
      const resp = await fetch("/api/callcenter/sms/send", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          booking_id: bookingId ? Number(bookingId) : null,
          phone: document.getElementById("cs-phone").value.trim(),
          source_language: state.lastSmsSourceLang,
          message_hindi: msg,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        document.getElementById("cs-feedback").textContent = `Status: ${data.status} — ${data.error || "Not sent"}`;
        Dharti.toast(`SMS not sent (${data.status}): ${data.error || ""}`, "error");
      } else {
        document.getElementById("cs-feedback").textContent = `Accepted by ${data.sms.gateway} (${data.status})`;
        Dharti.toast(`SMS status: ${data.status}`, "success");
      }
      await Promise.all([loadSms(), loadOverview()]);
    } finally {
      btn.disabled = false;
    }
  });

  async function loadSms() {
    const data = await Dharti.api("/api/sms");
    state.smsMessages = data.messages || [];
    renderSms();
  }

  function renderSms() {
    const q = document.getElementById("cs-search").value.trim().toLowerCase();
    const st = document.getElementById("cs-status").value;
    const rows = state.smsMessages.filter((m) => {
      if (st !== "all" && m.status !== st) return false;
      if (!q) return true;
      return (m.recipient_name || "").toLowerCase().includes(q)
        || (m.recipient_phone || "").includes(q)
        || (m.message_hindi || "").toLowerCase().includes(q);
    });
    const wrap = document.getElementById("cc-sms-wrap");
    if (!rows.length) {
      wrap.innerHTML = `<div class="empty-state">No SMS messages match your filters.</div>`;
      return;
    }
    wrap.innerHTML = `<table>
      <thead><tr><th>Farmer</th><th>Mobile</th><th>Message (Hindi)</th><th>Gateway</th><th>Status</th><th>Time</th><th>Action</th></tr></thead>
      <tbody>
        ${rows.map((m) => `<tr>
          <td><strong>${Dharti.esc(m.recipient_name)}</strong></td>
          <td>${Dharti.esc(m.recipient_phone)}</td>
          <td class="cc-sms-cell hindi-text">${Dharti.esc(m.message_hindi)}</td>
          <td>${Dharti.esc(m.gateway)}</td>
          <td>${smsStatusBadge(m.status)}${m.error_message ? `<div class="field-hint">${Dharti.esc(m.error_message)}</div>` : ""}</td>
          <td>${Dharti.esc(m.created_at || "—")}</td>
          <td><button class="btn btn-outline btn-sm" data-resend-sms="${m.id}">Resend</button></td>
        </tr>`).join("")}
      </tbody>
    </table>`;
    wrap.querySelectorAll("[data-resend-sms]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const resp = await fetch(`/api/callcenter/sms/${btn.dataset.resendSms}/resend`, {
          method: "POST",
          credentials: "same-origin",
        });
        const data = await resp.json();
        Dharti.toast(
          resp.ok ? `Resend status: ${data.status}` : `Resend not sent (${data.status}): ${data.error || ""}`,
          resp.ok ? "success" : "error"
        );
        await Promise.all([loadSms(), loadOverview()]);
      });
    });
  }

  document.getElementById("cs-search").addEventListener("input", renderSms);
  document.getElementById("cs-status").addEventListener("change", renderSms);

  // Boot
  (async function init() {
    await loadMeta();
    await Promise.all([loadOverview(), loadBookings(), loadCallHistory(), loadSms(), pollLiveCalls()]);
    setInterval(pollLiveCalls, 2500);
    setInterval(updateTimers, 1000);
  })();
})();
