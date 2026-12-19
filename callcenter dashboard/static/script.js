document.addEventListener("DOMContentLoaded", () => {

    // Data state
    let equipmentCatalog = [];
    let equipmentRateMap = {};
    let allBookings = [];
    let allCalls = [];
    let allSms = [];
    let allFarmers = [];

    // Real-time multi-call queue state (FIFO arrival order)
    let waitingQueue = [];
    let connectedQueue = [];
    let recentMissedQueue = [];

    let activeCall = null;          // { id, call_sid, name, phone, startedAtMs }
    let activeTwilioCall = null;
    let isMuted = false;
    let twilioDevice = null;
    const twilioCallsBySid = new Map();

    let selectedSmsSourceLang = "Malayalam";

    const pages = document.querySelectorAll(".page");
    const navItems = document.querySelectorAll(".nav-item[data-page]");
    const pageTitle = document.getElementById("page-title");

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    function ordinalLabel(index) {
        const n = index + 1;
        const mod100 = n % 100;
        if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
        const suffix = { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
        return `${n}${suffix}`;
    }

    function todayISO() {
        const d = new Date();
        const yyyy = d.getFullYear();
        const mm = String(d.getMonth() + 1).padStart(2, "0");
        const dd = String(d.getDate()).padStart(2, "0");
        return `${yyyy}-${mm}-${dd}`;
    }

    function computeEndDate(startISO, days) {
        if (!startISO) return "";
        const n = Math.max(1, parseInt(days, 10) || 1);
        const [y, m, d] = startISO.split("-").map(Number);
        const dt = new Date(y, m - 1, d);
        dt.setDate(dt.getDate() + (n - 1));
        const yyyy = dt.getFullYear();
        const mm = String(dt.getMonth() + 1).padStart(2, "0");
        const dd = String(dt.getDate()).padStart(2, "0");
        return `${yyyy}-${mm}-${dd}`;
    }

    function formatINR(value) {
        const num = Number(value || 0);
        return `₹${num.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
    }

    function formatTimestamp(isoString) {
        if (!isoString) return "—";
        const dt = new Date(isoString);
        if (Number.isNaN(dt.getTime())) return isoString;
        return dt.toLocaleString("en-IN");
    }

    function formatArrivalTime(isoString) {
        if (!isoString) return "—";
        const dt = new Date(isoString);
        if (Number.isNaN(dt.getTime())) return isoString;
        return dt.toLocaleTimeString("en-IN", {
            hour: "2-digit",
            minute: "2-digit",
            second: "2-digit",
        });
    }

    function formatMMSS(totalSeconds) {
        const s = Math.max(0, Math.floor(totalSeconds || 0));
        const mins = String(Math.floor(s / 60)).padStart(2, "0");
        const secs = String(s % 60).padStart(2, "0");
        return `${mins}:${secs}`;
    }

    function elapsedSecondsFromISO(isoString) {
        if (!isoString) return 0;
        const dt = new Date(isoString);
        if (Number.isNaN(dt.getTime())) return 0;
        return Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
    }

    function getStatusBadgeClass(status) {
        const s = (status || "").toLowerCase().replace(/\s+/g, "_");
        const map = {
            waiting: "badge-waiting",
            ringing: "badge-waiting",
            new: "badge-waiting",
            unanswered: "badge-waiting",
            missed: "badge-missed",
            no_answer: "badge-missed",
            rejected: "badge-rejected",
            failed: "badge-failed",
            undelivered: "badge-undelivered",
            cancelled: "badge-cancelled",
            in_progress: "badge-connected",
            connected: "badge-connected",
            completed: "badge-completed",
            confirmed: "badge-confirmed",
            answered: "badge-completed",
            sent: "badge-sent",
            delivered: "badge-delivered",
            queued: "badge-queued",
            not_sent: "badge-not_sent",
            draft: "badge-draft",
        };
        return map[s] || "badge-pending";
    }

    function displayStatusLabel(status) {
        const s = (status || "").toLowerCase();
        if (s === "ringing" || s === "new" || s === "unanswered") return "Waiting";
        if (s === "in progress") return "Connected";
        return status || "Pending";
    }

    function createBadge(text) {
        const span = document.createElement("span");
        const label = displayStatusLabel(text);
        span.className = `badge ${getStatusBadgeClass(text)}`;
        span.textContent = label;
        return span;
    }

    function setFeedback(elId, message, isError = false) {
        const el = document.getElementById(elId);
        if (!el) return;
        el.textContent = message;
        el.className = isError ? "feedback-err" : "feedback-ok";
    }

    function cleanCallerName(call) {
        const name = (call.display_name || call.name || "").trim();
        return name || "Unknown Farmer";
    }

    // -------------------------------------------------------------------------
    // Navigation (SPA — no unnecessary page refresh)
    // -------------------------------------------------------------------------

    function showPage(name) {
        pages.forEach(page => page.classList.toggle("hidden", page.id !== name));
        navItems.forEach(item => item.classList.toggle("active", item.dataset.page === name));

        const titles = {
            overview: "Executive Overview",
            calls: "Incoming Calls",
            history: "Call History",
            booking: "New Booking",
            bookings: "Bookings",
            sms: "SMS Confirmation",
            farmers: "Farmer Details",
        };

        if (pageTitle) pageTitle.textContent = titles[name] || "Executive Console";
    }

    navItems.forEach(item => item.addEventListener("click", () => showPage(item.dataset.page)));
    document.querySelectorAll("[data-go]").forEach(btn => {
        btn.addEventListener("click", () => showPage(btn.dataset.go));
    });

    // -------------------------------------------------------------------------
    // Telephony & SMS Configuration Status
    // -------------------------------------------------------------------------

    async function loadConfigStatus() {
        try {
            const resp = await fetch("/api/config/status");
            const cfg = await resp.json();

            const tel = cfg.telephony || {};
            const sms = cfg.sms || {};

            const pill = document.getElementById("telephony-pill");
            const sidebarDot = document.getElementById("sidebar-status-dot");
            const sidebarText = document.getElementById("sidebar-status-text");
            const telDetail = document.getElementById("telephony-status-detail");
            const connectBtn = document.getElementById("connect-voice-btn");
            const smsStatus = document.getElementById("sms-gateway-status");
            const notice = document.getElementById("config-notice");

            if (tel.configured) {
                pill.textContent = `Live Telephony: Ready (${tel.business_number})`;
                pill.className = "connection-pill pill-on";
                sidebarDot.classList.remove("dot-warn");
                sidebarText.textContent = "Live Telephony Ready";
                telDetail.textContent = `Twilio Voice configured for business number ${tel.business_number}. Click "Connect Live Phone" to receive incoming farmer calls directly in your browser.`;
                connectBtn.disabled = false;
            } else {
                pill.textContent = "Live Telephony: Offline";
                pill.className = "connection-pill pill-off";
                sidebarDot.classList.add("dot-warn");
                sidebarText.textContent = "Executive Online";
                const reason = !tel.sdk_installed
                    ? "Install packages with 'pip install -r requirements.txt' and configure Twilio credentials in .env."
                    : `Configure Twilio settings in .env: ${(tel.missing || []).join(", ")}.`;
                telDetail.textContent = reason;
                connectBtn.disabled = true;
            }

            if (sms.configured) {
                smsStatus.textContent = `Active Gateway: ${sms.label}${sms.dlt_configured ? " (DLT configured)" : ""}. Messages are sent only after you click Approve & Send.`;
            } else {
                smsStatus.textContent = "SMS Gateway not configured. Preview & edit Hindi messages below; add Twilio or Fast2SMS credentials in .env to dispatch live SMS.";
            }

            const notices = [];
            if (!tel.configured) notices.push("Live phone calling requires Twilio credentials in .env.");
            if (!sms.configured) notices.push("Real Hindi SMS delivery requires Twilio or Fast2SMS credentials in .env.");
            if (notices.length) {
                notice.textContent = notices.join(" • ");
                notice.classList.remove("hidden");
            } else {
                notice.classList.add("hidden");
            }
        } catch (err) {
            console.error("Failed to load config status:", err);
        }
    }

    // -------------------------------------------------------------------------
    // Real Twilio Browser Voice SDK (supports multiple simultaneous calls)
    // -------------------------------------------------------------------------

    async function connectLiveVoice() {
        const connectBtn = document.getElementById("connect-voice-btn");
        if (!window.Twilio || !window.Twilio.Device) {
            alert("Twilio Voice SDK failed to load. Check your internet connection.");
            return;
        }
        try {
            connectBtn.disabled = true;
            connectBtn.textContent = "Connecting...";
            const resp = await fetch("/api/telephony/token");
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Unable to fetch Twilio Voice token.");

            if (twilioDevice) {
                twilioDevice.destroy();
                twilioDevice = null;
            }

            twilioDevice = new window.Twilio.Device(data.token, {
                logLevel: 1,
                codecPreferences: ["opus", "pcmu"],
            });

            twilioDevice.on("registered", () => {
                connectBtn.textContent = "Live Phone Connected";
                const pill = document.getElementById("telephony-pill");
                pill.textContent = `Live Telephony: Connected (${data.business_number})`;
                pill.className = "connection-pill pill-on";
                document.getElementById("sidebar-status-dot").classList.remove("dot-warn");
                document.getElementById("sidebar-status-text").textContent = "Live Phone Connected";
            });

            twilioDevice.on("error", err => {
                console.error("Twilio Device Error:", err);
                connectBtn.disabled = false;
                connectBtn.textContent = "Reconnect Live Phone";
                alert(`Twilio Voice error: ${err.message}`);
            });

            twilioDevice.on("incoming", call => {
                const sid = call.parameters.CallSid;
                if (sid) twilioCallsBySid.set(sid, call);

                call.on("cancel", () => {
                    if (sid) twilioCallsBySid.delete(sid);
                    pollLiveCalls();
                    refreshCallsAndStats();
                });

                call.on("disconnect", () => {
                    if (sid) twilioCallsBySid.delete(sid);
                    if (activeTwilioCall === call) {
                        clearActiveCall();
                    }
                    pollLiveCalls();
                    refreshCallsAndStats();
                });

                // Immediately refresh FIFO queue from backend
                pollLiveCalls();
            });

            await twilioDevice.register();
        } catch (err) {
            console.error(err);
            connectBtn.disabled = false;
            connectBtn.textContent = "Connect Live Phone";
            alert(err.message);
        }
    }

    const connectVoiceBtn = document.getElementById("connect-voice-btn");
    if (connectVoiceBtn) connectVoiceBtn.addEventListener("click", connectLiveVoice);

    // -------------------------------------------------------------------------
    // Multi-Call FIFO Queue Actions: Accept, Reject, Mute, End Call
    // -------------------------------------------------------------------------

    function syncActiveCallUI() {
        const sideWrap = document.getElementById("side-active-call-wrap");
        const centerWrap = document.getElementById("active-call-wrapper");

        if (!activeCall) {
            sideWrap.classList.add("hidden");
            centerWrap.classList.add("hidden");
            return;
        }

        const name = activeCall.name || "Unknown Farmer";
        const phone = activeCall.phone || "—";

        document.getElementById("side-active-name").textContent = name;
        document.getElementById("side-active-phone").textContent = phone;
        sideWrap.classList.remove("hidden");

        document.getElementById("active-caller-name").textContent = name;
        document.getElementById("active-number").textContent = phone;
        centerWrap.classList.remove("hidden");

        // Pre-fill caller ID into booking forms
        const cleanDigits = phone.replace(/\D/g, "").slice(-10);
        if (cleanDigits) {
            const icPhone = document.getElementById("ic-phone");
            const mainPhone = document.getElementById("farmer-phone");
            if (icPhone && !icPhone.value) icPhone.value = cleanDigits;
            if (mainPhone && !mainPhone.value) mainPhone.value = cleanDigits;
        }

        syncMuteButtons();
        updateLiveTimers();
    }

    function syncMuteButtons() {
        const label = isMuted ? "🔇 Unmute" : "🎤 Mute";
        ["mute-call", "side-mute-btn"].forEach(id => {
            const btn = document.getElementById(id);
            if (!btn) return;
            btn.textContent = label;
            btn.classList.toggle("muted-active", isMuted);
            btn.disabled = !activeCall || !activeTwilioCall;
            if (activeCall && !activeTwilioCall) {
                btn.title = "Mute is available when connected through live Twilio audio";
            } else {
                btn.title = isMuted ? "Unmute microphone" : "Mute microphone";
            }
        });
    }

    function clearActiveCall() {
        activeCall = null;
        activeTwilioCall = null;
        isMuted = false;
        syncActiveCallUI();
    }

    async function acceptQueuedCall(call) {
        if (activeCall && activeCall.id !== call.id) {
            alert(
                `Call with ${activeCall.name} (${activeCall.phone}) is already connected.\n` +
                `End the active call before accepting the next waiting caller. Other waiting calls remain in queue.`
            );
            return;
        }

        const twilioCall = call.call_sid ? twilioCallsBySid.get(call.call_sid) : null;
        if (twilioCall) {
            try {
                twilioCall.accept();
                activeTwilioCall = twilioCall;
            } catch (err) {
                console.error("Error accepting Twilio call:", err);
                alert(`Unable to accept call: ${err.message}`);
                return;
            }
        }

        try {
            const resp = await fetch(`/api/calls/${call.id}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: "In Progress" }),
            });
            if (!resp.ok) throw new Error("Failed to update call status.");
        } catch (err) {
            console.error(err);
        }

        isMuted = false;
        activeCall = {
            id: call.id,
            call_sid: call.call_sid || null,
            name: cleanCallerName(call),
            phone: call.phone || "Unknown",
            startedAtMs: Date.now(),
        };

        // Pre-fill caller phone freshly into in-call booking form
        const cleanDigits = (call.phone || "").replace(/\D/g, "").slice(-10);
        if (cleanDigits) {
            document.getElementById("ic-phone").value = cleanDigits;
        }

        syncActiveCallUI();
        await Promise.all([pollLiveCalls(), refreshCallsAndStats()]);
    }

    async function rejectQueuedCall(call) {
        const twilioCall = call.call_sid ? twilioCallsBySid.get(call.call_sid) : null;
        if (twilioCall) {
            try {
                twilioCall.reject();
            } catch (err) {
                console.error("Error rejecting Twilio call:", err);
            }
            twilioCallsBySid.delete(call.call_sid);
        }

        try {
            await fetch(`/api/calls/${call.id}`, {
                method: "PATCH",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ status: "Rejected" }),
            });
        } catch (err) {
            console.error("Failed to mark call as Rejected:", err);
        }

        await Promise.all([pollLiveCalls(), refreshCallsAndStats()]);
    }

    function toggleMute() {
        if (!activeTwilioCall) return;
        isMuted = !isMuted;
        activeTwilioCall.mute(isMuted);
        syncMuteButtons();
    }

    async function endActiveCall() {
        if (!activeCall) return;
        const callToEnd = { ...activeCall };
        const duration = Math.max(0, Math.floor((Date.now() - callToEnd.startedAtMs) / 1000));

        if (activeTwilioCall) {
            try {
                activeTwilioCall.disconnect();
            } catch (err) {
                console.error(err);
            }
            if (callToEnd.call_sid) twilioCallsBySid.delete(callToEnd.call_sid);
        } else if (callToEnd.call_sid) {
            await fetch(`/api/telephony/calls/${encodeURIComponent(callToEnd.call_sid)}/end`, {
                method: "POST",
            }).catch(console.error);
        }

        clearActiveCall();

        await fetch(`/api/calls/${callToEnd.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "Completed", duration_seconds: duration }),
        }).catch(console.error);

        await Promise.all([pollLiveCalls(), refreshCallsAndStats()]);
    }

    document.getElementById("mute-call").addEventListener("click", toggleMute);
    document.getElementById("side-mute-btn").addEventListener("click", toggleMute);
    document.getElementById("end-call").addEventListener("click", endActiveCall);
    document.getElementById("side-end-btn").addEventListener("click", endActiveCall);
    document.getElementById("toggle-incall-booking").addEventListener("click", () => {
        document.getElementById("incall-booking-panel").classList.toggle("hidden");
    });

    // -------------------------------------------------------------------------
    // Render Queue Cards (Right Side Panel + Incoming Calls Page)
    // -------------------------------------------------------------------------

    function buildQueueCard(call, index) {
        const card = document.createElement("div");
        card.className = "queue-card";

        const header = document.createElement("div");
        header.className = "queue-card-header";

        const orderPill = document.createElement("span");
        orderPill.className = "queue-order-pill";
        orderPill.textContent = ordinalLabel(index);

        const statusBadge = createBadge(call.status || "Waiting");
        header.appendChild(orderPill);
        header.appendChild(statusBadge);

        const nameEl = document.createElement("div");
        nameEl.className = "queue-caller-name";
        nameEl.textContent = cleanCallerName(call);

        const phoneEl = document.createElement("div");
        phoneEl.className = "queue-caller-phone";
        phoneEl.textContent = call.phone || "No phone number";

        const metaRow = document.createElement("div");
        metaRow.className = "queue-meta-row";

        const arrivedSpan = document.createElement("span");
        arrivedSpan.textContent = `Arrived: ${formatArrivalTime(call.created_at)}`;

        const waitSpan = document.createElement("span");
        waitSpan.className = "queue-wait-timer";
        waitSpan.dataset.createdAt = call.created_at || "";
        waitSpan.textContent = `Waiting ${formatMMSS(elapsedSecondsFromISO(call.created_at))}`;

        metaRow.appendChild(arrivedSpan);
        metaRow.appendChild(waitSpan);

        const actions = document.createElement("div");
        actions.className = "queue-card-actions";

        const acceptBtn = document.createElement("button");
        acceptBtn.type = "button";
        acceptBtn.className = "accept-btn";
        acceptBtn.textContent = "Accept";
        acceptBtn.addEventListener("click", () => acceptQueuedCall(call));

        const rejectBtn = document.createElement("button");
        rejectBtn.type = "button";
        rejectBtn.className = "reject-btn";
        rejectBtn.textContent = "Reject";
        rejectBtn.addEventListener("click", () => rejectQueuedCall(call));

        actions.appendChild(acceptBtn);
        actions.appendChild(rejectBtn);

        card.appendChild(header);
        card.appendChild(nameEl);
        card.appendChild(phoneEl);
        card.appendChild(metaRow);
        card.appendChild(actions);

        return card;
    }

    function renderSidePanelQueue() {
        const waitingCountEl = document.getElementById("queue-waiting-count");
        const waitingListEl = document.getElementById("side-waiting-list");
        const missedListEl = document.getElementById("side-missed-list");
        const mainCallsListEl = document.getElementById("incoming-calls-list");

        waitingCountEl.textContent = String(waitingQueue.length);

        // Waiting calls strictly in FIFO order (1st, 2nd, 3rd...)
        waitingListEl.innerHTML = "";
        mainCallsListEl.innerHTML = "";

        if (!waitingQueue.length) {
            const emptySide = document.createElement("div");
            emptySide.className = "side-empty";
            emptySide.textContent = "No waiting farmer calls right now.";
            waitingListEl.appendChild(emptySide);

            const emptyMain = document.createElement("p");
            emptyMain.className = "empty-state";
            emptyMain.textContent = "No waiting incoming calls right now. Incoming farmer calls appear here and in the right-side panel in arrival order.";
            mainCallsListEl.appendChild(emptyMain);
        } else {
            waitingQueue.forEach((call, index) => {
                waitingListEl.appendChild(buildQueueCard(call, index));
                mainCallsListEl.appendChild(buildQueueCard(call, index));
            });
        }

        // Recent rejected / missed
        missedListEl.innerHTML = "";
        if (!recentMissedQueue.length) {
            const emptyMissed = document.createElement("div");
            emptyMissed.className = "side-empty side-empty-sm";
            emptyMissed.textContent = "No recent missed or rejected calls.";
            missedListEl.appendChild(emptyMissed);
        } else {
            recentMissedQueue.forEach(call => {
                const row = document.createElement("div");
                row.className = "missed-card";

                const info = document.createElement("div");
                const title = document.createElement("strong");
                title.textContent = cleanCallerName(call);
                const sub = document.createElement("span");
                sub.className = "cell-sub";
                sub.textContent = `${call.phone || "—"} • ${formatArrivalTime(call.created_at)}`;
                info.appendChild(title);
                info.appendChild(sub);

                row.appendChild(info);
                row.appendChild(createBadge(call.status));
                missedListEl.appendChild(row);
            });
        }

        // Update Incoming Calls summary cards
        document.getElementById("calls-page-waiting").textContent = String(waitingQueue.length);
        document.getElementById("calls-page-active").textContent = String(connectedQueue.length);
        document.getElementById("calls-page-missed").textContent = String(
            allCalls.filter(c => ["Missed", "No Answer", "Rejected"].includes(c.status)).length
        );
    }

    function updateLiveTimers() {
        // Active call duration timer
        if (activeCall) {
            const elapsed = Math.max(0, Math.floor((Date.now() - activeCall.startedAtMs) / 1000));
            const formatted = formatMMSS(elapsed);
            const sideDur = document.getElementById("side-active-duration");
            const topDur = document.getElementById("call-duration");
            if (sideDur) sideDur.textContent = formatted;
            if (topDur) topDur.textContent = formatted;
        }

        // Waiting timers on every queued card
        document.querySelectorAll(".queue-wait-timer").forEach(el => {
            const created = el.dataset.createdAt;
            if (!created) return;
            el.textContent = `Waiting ${formatMMSS(elapsedSecondsFromISO(created))}`;
        });
    }

    async function pollLiveCalls() {
        try {
            const resp = await fetch("/api/calls/live");
            const data = await resp.json();

            waitingQueue = data.waiting_calls || [];
            connectedQueue = data.connected_calls || [];
            recentMissedQueue = data.recent_missed_calls || [];

            // Sync active call if backend shows an In Progress call (e.g., after refresh)
            if (!activeCall && connectedQueue.length > 0) {
                const firstConnected = connectedQueue[0];
                const startedMs = firstConnected.answered_at
                    ? new Date(firstConnected.answered_at).getTime()
                    : Date.now();
                activeCall = {
                    id: firstConnected.id,
                    call_sid: firstConnected.call_sid || null,
                    name: cleanCallerName(firstConnected),
                    phone: firstConnected.phone || "Unknown",
                    startedAtMs: Number.isNaN(startedMs) ? Date.now() : startedMs,
                };
                syncActiveCallUI();
            } else if (activeCall && !connectedQueue.some(c => c.id === activeCall.id)) {
                // Active call ended on backend (e.g., farmer hung up)
                clearActiveCall();
            }

            renderSidePanelQueue();
        } catch {
            // Silent ignore during transient reload
        }
    }

    // -------------------------------------------------------------------------
    // Equipment Catalog & Rental Calculation
    // -------------------------------------------------------------------------

    async function loadEquipment() {
        const resp = await fetch("/api/equipment");
        equipmentCatalog = await resp.json();
        equipmentRateMap = {};
        equipmentCatalog.forEach(eq => {
            equipmentRateMap[eq.name] = Number(eq.daily_rate);
        });

        document.querySelectorAll(".equipment-select").forEach(select => {
            const prev = select.value;
            select.innerHTML = "";
            equipmentCatalog.forEach(eq => {
                const opt = document.createElement("option");
                opt.value = eq.name;
                opt.textContent = `${eq.name} (${eq.name_hi}) — ${formatINR(eq.daily_rate)}/day`;
                select.appendChild(opt);
            });
            if (prev && equipmentRateMap[prev] !== undefined) select.value = prev;
        });

        updateMainRentalSummary();
        updateInCallSummary();
    }

    function getMainSelectedDays() {
        const preset = document.getElementById("duration-preset").value;
        if (preset === "custom") {
            return Math.max(1, parseInt(document.getElementById("farmer-custom-days").value, 10) || 1);
        }
        return Math.max(1, parseInt(preset, 10) || 1);
    }

    function updateMainRentalSummary() {
        const eq = document.getElementById("farmer-equipment").value;
        const start = document.getElementById("farmer-start-date").value;
        const days = getMainSelectedDays();
        const rate = equipmentRateMap[eq] || 0;
        const end = computeEndDate(start, days);
        const total = rate * days;

        document.getElementById("farmer-end-date").value = end;
        document.getElementById("summary-daily-rate").textContent = `${formatINR(rate)} / day`;
        document.getElementById("summary-days").textContent = `${days} ${days === 1 ? "Day" : "Days"}`;
        document.getElementById("summary-start").textContent = start || "—";
        document.getElementById("summary-end").textContent = end || "—";
        document.getElementById("summary-total").textContent = formatINR(total);
    }

    function updateInCallSummary() {
        const eq = document.getElementById("ic-equipment").value;
        const start = document.getElementById("ic-start").value;
        const days = Math.max(1, parseInt(document.getElementById("ic-days").value, 10) || 1);
        const rate = equipmentRateMap[eq] || 0;
        document.getElementById("ic-end").value = computeEndDate(start, days);
        document.getElementById("ic-total-display").textContent = formatINR(rate * days);
    }

    function updateEditSummary() {
        const eq = document.getElementById("edit-equipment").value;
        const start = document.getElementById("edit-start").value;
        const days = Math.max(1, parseInt(document.getElementById("edit-days").value, 10) || 1);
        const rate = equipmentRateMap[eq] || 0;
        document.getElementById("edit-end").value = computeEndDate(start, days);
        document.getElementById("edit-total-display").textContent = formatINR(rate * days);
    }

    document.getElementById("farmer-booking-date").value = todayISO();
    document.getElementById("farmer-start-date").value = todayISO();
    document.getElementById("ic-start").value = todayISO();

    document.getElementById("duration-preset").addEventListener("change", e => {
        document.getElementById("custom-days-wrap").classList.toggle("hidden", e.target.value !== "custom");
        updateMainRentalSummary();
    });
    ["farmer-equipment", "farmer-start-date", "farmer-custom-days"].forEach(id => {
        document.getElementById(id).addEventListener("input", updateMainRentalSummary);
        document.getElementById(id).addEventListener("change", updateMainRentalSummary);
    });
    ["ic-equipment", "ic-start", "ic-days"].forEach(id => {
        document.getElementById(id).addEventListener("input", updateInCallSummary);
        document.getElementById(id).addEventListener("change", updateInCallSummary);
    });
    ["edit-equipment", "edit-start", "edit-days"].forEach(id => {
        document.getElementById(id).addEventListener("input", updateEditSummary);
        document.getElementById(id).addEventListener("change", updateEditSummary);
    });

    document.getElementById("reset-booking-btn").addEventListener("click", () => {
        setTimeout(() => {
            document.getElementById("farmer-booking-date").value = todayISO();
            document.getElementById("farmer-start-date").value = todayISO();
            document.getElementById("custom-days-wrap").classList.add("hidden");
            updateMainRentalSummary();
        }, 0);
    });

    // -------------------------------------------------------------------------
    // Booking Creation (Main Form + In-Call Form)
    // -------------------------------------------------------------------------

    async function submitBookingPayload(payload) {
        const resp = await fetch("/api/bookings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });
        const result = await resp.json();
        if (!resp.ok) throw new Error(result.error || "Failed to save booking.");
        return result;
    }

    function openSmsComposerWithBooking(booking, previewObj) {
        selectedSmsSourceLang = previewObj?.source_language || "Malayalam";
        document.getElementById("sms-booking-select").value = String(booking.id);
        document.getElementById("sms-recipient-phone").value = booking.phone;
        document.getElementById("sms-recipient-name").value = booking.name;
        document.getElementById("sms-preview").value = previewObj?.message_text || "";
        document.getElementById("sms-lang-badge").textContent = `${selectedSmsSourceLang} → Hindi`;
        setFeedback("sms-send-feedback", "Review the Hindi message and click Approve & Send.");
    }

    document.getElementById("booking-form").addEventListener("submit", async e => {
        e.preventDefault();
        const form = e.target;
        const data = Object.fromEntries(new FormData(form).entries());
        data.number_of_days = getMainSelectedDays();
        data.acres = Number(data.acres || 0);
        if (activeCall) data.call_id = activeCall.id;

        try {
            const result = await submitBookingPayload(data);
            alert(`Booking ${result.booking_code} saved! Total: ${formatINR(result.booking.total_amount)}.`);
            form.reset();
            document.getElementById("farmer-booking-date").value = todayISO();
            document.getElementById("farmer-start-date").value = todayISO();
            document.getElementById("custom-days-wrap").classList.add("hidden");
            updateMainRentalSummary();

            await refreshAll();
            openSmsComposerWithBooking(result.booking, result.sms_preview);
            showPage("sms");
        } catch (err) {
            alert(err.message);
        }
    });

    document.getElementById("incall-booking-form").addEventListener("submit", async e => {
        e.preventDefault();
        const form = e.target;
        const data = Object.fromEntries(new FormData(form).entries());
        data.booking_date = todayISO();
        data.number_of_days = Math.max(1, parseInt(data.number_of_days, 10) || 1);
        if (activeCall) data.call_id = activeCall.id;

        try {
            const result = await submitBookingPayload(data);
            if (activeCall && activeCall.name === "Unknown Farmer") {
                activeCall.name = data.name;
                syncActiveCallUI();
            }
            setFeedback(
                "incall-booking-feedback",
                `Saved ${result.booking_code} (${formatINR(result.booking.total_amount)})! Hindi SMS preview is ready.`
            );
            await refreshAll();
            openSmsComposerWithBooking(result.booking, result.sms_preview);
            form.reset();
            document.getElementById("ic-start").value = todayISO();
            if (activeCall) {
                document.getElementById("ic-phone").value = (activeCall.phone || "").replace(/\D/g, "").slice(-10);
            }
            updateInCallSummary();
        } catch (err) {
            setFeedback("incall-booking-feedback", err.message, true);
        }
    });

    // -------------------------------------------------------------------------
    // Bookings Table & Edit Modal
    // -------------------------------------------------------------------------

    function renderBookingsTable() {
        const tbody = document.getElementById("booking-table");
        const recent = document.getElementById("recent-bookings");
        const query = (document.getElementById("booking-search").value || "").trim().toLowerCase();

        const filtered = allBookings.filter(b =>
            !query
            || (b.name || "").toLowerCase().includes(query)
            || (b.phone || "").includes(query)
            || (b.booking_code || "").toLowerCase().includes(query)
            || (b.district || "").toLowerCase().includes(query)
            || (b.village || "").toLowerCase().includes(query)
        );

        tbody.innerHTML = "";
        if (!filtered.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 8;
            td.className = "empty-state";
            td.textContent = query ? "No matching bookings found." : "No bookings recorded yet.";
            tr.appendChild(td);
            tbody.appendChild(tr);
        } else {
            filtered.forEach(b => {
                const tr = document.createElement("tr");

                const idTd = document.createElement("td");
                idTd.innerHTML = `<strong>${b.booking_code}</strong>`;
                const dateSub = document.createElement("span");
                dateSub.className = "cell-sub";
                dateSub.textContent = `Booked: ${b.booking_date || "—"}`;
                idTd.appendChild(dateSub);
                tr.appendChild(idTd);

                const farmerTd = document.createElement("td");
                const nameEl = document.createElement("strong");
                nameEl.textContent = b.name;
                const phoneEl = document.createElement("span");
                phoneEl.className = "cell-sub";
                phoneEl.textContent = b.phone;
                farmerTd.appendChild(nameEl);
                farmerTd.appendChild(phoneEl);
                tr.appendChild(farmerTd);

                const addrTd = document.createElement("td");
                const addrLine = [b.address, b.village, b.panchayat, b.district].filter(Boolean).join(", ");
                addrTd.textContent = addrLine || "—";
                if (b.pin_code) {
                    const pinEl = document.createElement("span");
                    pinEl.className = "cell-sub";
                    pinEl.textContent = `PIN: ${b.pin_code}`;
                    addrTd.appendChild(pinEl);
                }
                tr.appendChild(addrTd);

                const eqTd = document.createElement("td");
                eqTd.textContent = b.equipment;
                const rateSub = document.createElement("span");
                rateSub.className = "cell-sub";
                rateSub.textContent = `${formatINR(b.daily_rate)}/day`;
                eqTd.appendChild(rateSub);
                tr.appendChild(eqTd);

                const periodTd = document.createElement("td");
                periodTd.textContent = `${b.start_date} to ${b.end_date}`;
                const durSub = document.createElement("span");
                durSub.className = "cell-sub";
                durSub.textContent = `${b.number_of_days} ${b.number_of_days === 1 ? "Day" : "Days"}`;
                periodTd.appendChild(durSub);
                tr.appendChild(periodTd);

                const totalTd = document.createElement("td");
                const totalStrong = document.createElement("strong");
                totalStrong.textContent = formatINR(b.total_amount);
                totalTd.appendChild(totalStrong);
                tr.appendChild(totalTd);

                const statusTd = document.createElement("td");
                statusTd.appendChild(createBadge(b.status));
                tr.appendChild(statusTd);

                const actionTd = document.createElement("td");
                const editBtn = document.createElement("button");
                editBtn.type = "button";
                editBtn.className = "mini-btn";
                editBtn.textContent = "Edit";
                editBtn.addEventListener("click", () => openEditModal(b));

                const smsBtn = document.createElement("button");
                smsBtn.type = "button";
                smsBtn.className = "mini-btn";
                smsBtn.textContent = "Hindi SMS";
                smsBtn.addEventListener("click", () => previewBookingSms(b.id, true));

                actionTd.appendChild(editBtn);
                actionTd.appendChild(smsBtn);
                tr.appendChild(actionTd);

                tbody.appendChild(tr);
            });
        }

        const smsSelect = document.getElementById("sms-booking-select");
        const prevSelect = smsSelect.value;
        smsSelect.innerHTML = "";
        const blank = document.createElement("option");
        blank.value = "";
        blank.textContent = "— Select a booking —";
        smsSelect.appendChild(blank);
        allBookings.forEach(b => {
            const opt = document.createElement("option");
            opt.value = String(b.id);
            opt.textContent = `${b.booking_code} — ${b.name} (${b.equipment}, ${formatINR(b.total_amount)})`;
            smsSelect.appendChild(opt);
        });
        if (prevSelect) smsSelect.value = prevSelect;

        recent.innerHTML = "";
        if (!allBookings.length) {
            const empty = document.createElement("p");
            empty.className = "empty-state";
            empty.textContent = "No bookings available yet.";
            recent.appendChild(empty);
        } else {
            allBookings.slice(0, 5).forEach(b => {
                const item = document.createElement("div");
                item.className = "recent-item";
                const info = document.createElement("span");
                info.textContent = `${b.booking_code} • ${b.name} — ${b.equipment} (${b.number_of_days}d • ${formatINR(b.total_amount)})`;
                item.appendChild(info);
                item.appendChild(createBadge(b.status));
                recent.appendChild(item);
            });
        }
    }

    document.getElementById("booking-search").addEventListener("input", renderBookingsTable);

    function openEditModal(booking) {
        document.getElementById("edit-booking-id").value = booking.id;
        document.getElementById("edit-modal-title").textContent = `Edit Booking ${booking.booking_code}`;
        document.getElementById("edit-name").value = booking.name || "";
        document.getElementById("edit-phone").value = booking.phone || "";
        document.getElementById("edit-address").value = booking.address || "";
        document.getElementById("edit-district").value = booking.district || "";
        document.getElementById("edit-panchayat").value = booking.panchayat || "";
        document.getElementById("edit-village").value = booking.village || "";
        document.getElementById("edit-pin").value = booking.pin_code || "";
        document.getElementById("edit-equipment").value = booking.equipment || "";
        document.getElementById("edit-status").value = booking.status || "Pending";
        document.getElementById("edit-start").value = booking.start_date || todayISO();
        document.getElementById("edit-days").value = booking.number_of_days || 1;
        document.getElementById("edit-booking-date").value = booking.booking_date || todayISO();
        document.getElementById("edit-notes").value = booking.notes || "";
        updateEditSummary();
        document.getElementById("edit-booking-modal").classList.remove("hidden");
    }

    document.getElementById("close-edit-modal").addEventListener("click", () => {
        document.getElementById("edit-booking-modal").classList.add("hidden");
    });

    document.getElementById("edit-booking-form").addEventListener("submit", async e => {
        e.preventDefault();
        const form = e.target;
        const bookingId = document.getElementById("edit-booking-id").value;
        const data = Object.fromEntries(new FormData(form).entries());
        data.number_of_days = Math.max(1, parseInt(data.number_of_days, 10) || 1);

        try {
            const resp = await fetch(`/api/bookings/${bookingId}`, {
                method: "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(data),
            });
            const result = await resp.json();
            if (!resp.ok) throw new Error(result.error || "Update failed");
            document.getElementById("edit-booking-modal").classList.add("hidden");
            alert(`Booking ${result.booking.booking_code} updated successfully!`);
            await refreshAll();
        } catch (err) {
            alert(err.message);
        }
    });

    // -------------------------------------------------------------------------
    // Call History Rendering
    // -------------------------------------------------------------------------

    function renderCallHistory() {
        const container = document.getElementById("call-history");
        const query = (document.getElementById("call-search").value || "").trim().toLowerCase();
        const statusFilter = document.getElementById("call-status-filter").value;

        const filtered = allCalls.filter(c => {
            const st = (c.status || "").toLowerCase();
            if (statusFilter !== "all" && st !== statusFilter) return false;
            if (!query) return true;
            return (c.name || "").toLowerCase().includes(query) || (c.phone || "").includes(query);
        });

        container.innerHTML = "";
        if (!filtered.length) {
            const empty = document.createElement("p");
            empty.className = "empty-state";
            empty.textContent = query ? "No matching calls found." : "No call history recorded yet.";
            container.appendChild(empty);
            return;
        }

        filtered.forEach(call => {
            const row = document.createElement("div");
            row.className = "call-row";

            const main = document.createElement("div");
            main.className = "call-row-main";

            const title = document.createElement("strong");
            title.textContent = cleanCallerName(call);

            const meta = document.createElement("span");
            meta.className = "call-row-meta";
            const dur = call.duration_seconds ? ` • ${call.duration_seconds}s` : "";
            meta.textContent = `${call.phone || "No number"}${dur} • ${formatTimestamp(call.created_at)}`;

            main.appendChild(title);
            main.appendChild(meta);

            const badges = document.createElement("div");
            badges.className = "call-row-badges";
            badges.appendChild(createBadge(call.status || "Missed"));

            row.appendChild(main);
            row.appendChild(badges);
            container.appendChild(row);
        });
    }

    document.getElementById("call-search").addEventListener("input", renderCallHistory);
    document.getElementById("call-status-filter").addEventListener("change", renderCallHistory);

    // -------------------------------------------------------------------------
    // Hindi SMS Confirmation & History Dashboard
    // -------------------------------------------------------------------------

    async function previewBookingSms(bookingId, navigateToPage = false) {
        if (!bookingId) return;
        try {
            const resp = await fetch("/api/sms/preview", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ booking_id: bookingId }),
            });
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.error || "Unable to generate SMS preview.");

            selectedSmsSourceLang = data.source_language;
            document.getElementById("sms-booking-select").value = String(data.booking_id);
            document.getElementById("sms-recipient-phone").value = data.phone;
            document.getElementById("sms-recipient-name").value = data.farmer_name;
            document.getElementById("sms-preview").value = data.message_text;
            document.getElementById("sms-lang-badge").textContent = `${data.source_language} → Hindi`;
            setFeedback("sms-send-feedback", "Ready for review before sending.");
            if (navigateToPage) showPage("sms");
        } catch (err) {
            setFeedback("sms-send-feedback", err.message, true);
        }
    }

    document.getElementById("sms-booking-select").addEventListener("change", e => {
        if (e.target.value) previewBookingSms(Number(e.target.value));
    });

    document.getElementById("regenerate-sms-btn").addEventListener("click", () => {
        const id = document.getElementById("sms-booking-select").value;
        if (!id) {
            setFeedback("sms-send-feedback", "Select a booking first.", true);
            return;
        }
        previewBookingSms(Number(id));
    });

    document.getElementById("send-sms-btn").addEventListener("click", async () => {
        const bookingId = document.getElementById("sms-booking-select").value;
        const messageText = document.getElementById("sms-preview").value.trim();
        const phone = document.getElementById("sms-recipient-phone").value.trim();
        const farmerName = document.getElementById("sms-recipient-name").value.trim();

        if (!messageText) {
            setFeedback("sms-send-feedback", "SMS message cannot be empty.", true);
            return;
        }

        const btn = document.getElementById("send-sms-btn");
        btn.disabled = true;
        setFeedback("sms-send-feedback", "Sending to SMS gateway...");

        try {
            const resp = await fetch("/api/sms/send", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    booking_id: bookingId ? Number(bookingId) : null,
                    phone,
                    farmer_name: farmerName,
                    source_language: selectedSmsSourceLang,
                    message_text: messageText,
                }),
            });
            const data = await resp.json();
            if (!resp.ok) {
                setFeedback(
                    "sms-send-feedback",
                    `Not sent (${data.delivery_status}): ${data.error || "Gateway rejected request."}`,
                    true
                );
            } else {
                setFeedback(
                    "sms-send-feedback",
                    `Accepted by ${data.sms.provider} — status: ${data.delivery_status}`
                );
            }
            await Promise.all([loadSmsHistory(), loadStats()]);
        } catch (err) {
            setFeedback("sms-send-feedback", err.message, true);
        } finally {
            btn.disabled = false;
        }
    });

    function renderSmsHistory() {
        const tbody = document.getElementById("sms-history-table");
        const query = (document.getElementById("sms-search").value || "").trim().toLowerCase();
        const statusFilter = document.getElementById("sms-status-filter").value;

        const filtered = allSms.filter(m => {
            if (statusFilter !== "all" && (m.delivery_status || "").toLowerCase() !== statusFilter) {
                return false;
            }
            if (!query) return true;
            return (m.farmer_name || "").toLowerCase().includes(query)
                || (m.phone || "").includes(query)
                || (m.booking_code || "").toLowerCase().includes(query)
                || (m.message_text || "").toLowerCase().includes(query);
        });

        tbody.innerHTML = "";
        if (!filtered.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 8;
            td.className = "empty-state";
            td.textContent = "No SMS records found.";
            tr.appendChild(td);
            tbody.appendChild(tr);
            return;
        }

        filtered.forEach(m => {
            const tr = document.createElement("tr");

            const bkTd = document.createElement("td");
            bkTd.innerHTML = `<strong>${m.booking_code || "—"}</strong>`;
            tr.appendChild(bkTd);

            const nameTd = document.createElement("td");
            nameTd.textContent = m.farmer_name || "—";
            tr.appendChild(nameTd);

            const phoneTd = document.createElement("td");
            phoneTd.textContent = m.phone;
            tr.appendChild(phoneTd);

            const msgTd = document.createElement("td");
            msgTd.className = "sms-msg-cell";
            msgTd.textContent = m.message_text;
            tr.appendChild(msgTd);

            const langTd = document.createElement("td");
            langTd.textContent = `${m.source_language || "Malayalam"} → ${m.target_language || "Hindi"}`;
            tr.appendChild(langTd);

            const dtTd = document.createElement("td");
            dtTd.textContent = formatTimestamp(m.sent_at || m.created_at);
            tr.appendChild(dtTd);

            const stTd = document.createElement("td");
            stTd.appendChild(createBadge(m.delivery_status));
            if (m.error_message) {
                const errSub = document.createElement("span");
                errSub.className = "cell-sub";
                errSub.textContent = m.error_message;
                stTd.appendChild(errSub);
            } else if (m.provider && m.provider !== "none") {
                const pSub = document.createElement("span");
                pSub.className = "cell-sub";
                pSub.textContent = m.provider;
                stTd.appendChild(pSub);
            }
            tr.appendChild(stTd);

            const actTd = document.createElement("td");
            const resendBtn = document.createElement("button");
            resendBtn.type = "button";
            resendBtn.className = "mini-btn";
            resendBtn.textContent = "Resend";
            resendBtn.addEventListener("click", async () => {
                const resp = await fetch(`/api/sms/${m.id}/resend`, { method: "POST" });
                const data = await resp.json();
                if (!resp.ok) {
                    alert(`Resend failed (${data.delivery_status}): ${data.error || "Unknown error"}`);
                } else {
                    alert(`Resend accepted — status: ${data.delivery_status}`);
                }
                await Promise.all([loadSmsHistory(), loadStats()]);
            });
            actTd.appendChild(resendBtn);
            tr.appendChild(actTd);

            tbody.appendChild(tr);
        });
    }

    document.getElementById("sms-search").addEventListener("input", renderSmsHistory);
    document.getElementById("sms-status-filter").addEventListener("change", renderSmsHistory);

    // -------------------------------------------------------------------------
    // Farmer Details Directory
    // -------------------------------------------------------------------------

    function renderFarmers() {
        const tbody = document.getElementById("farmers-table");
        const query = (document.getElementById("farmer-search").value || "").trim().toLowerCase();

        const filtered = allFarmers.filter(f =>
            !query
            || (f.name || "").toLowerCase().includes(query)
            || (f.phone || "").includes(query)
            || (f.district || "").toLowerCase().includes(query)
            || (f.panchayat || "").toLowerCase().includes(query)
            || (f.village || "").toLowerCase().includes(query)
        );

        tbody.innerHTML = "";
        if (!filtered.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 8;
            td.className = "empty-state";
            td.textContent = "No farmer profiles recorded yet.";
            tr.appendChild(td);
            tbody.appendChild(tr);
            return;
        }

        filtered.forEach(f => {
            const tr = document.createElement("tr");

            const nameTd = document.createElement("td");
            nameTd.innerHTML = `<strong>${f.name || "—"}</strong>`;
            const langSub = document.createElement("span");
            langSub.className = "cell-sub";
            langSub.textContent = `Prefers: ${f.preferred_language || "Malayalam"}`;
            nameTd.appendChild(langSub);
            tr.appendChild(nameTd);

            const phoneTd = document.createElement("td");
            phoneTd.textContent = f.phone;
            tr.appendChild(phoneTd);

            const addrTd = document.createElement("td");
            addrTd.textContent = f.address || "—";
            tr.appendChild(addrTd);

            const locTd = document.createElement("td");
            locTd.textContent = [f.district, f.panchayat, f.village].filter(Boolean).join(" / ") || "—";
            tr.appendChild(locTd);

            const pinTd = document.createElement("td");
            pinTd.textContent = f.pin_code || "—";
            tr.appendChild(pinTd);

            const bkTd = document.createElement("td");
            bkTd.textContent = String(f.total_bookings || 0);
            tr.appendChild(bkTd);

            const spentTd = document.createElement("td");
            spentTd.textContent = formatINR(f.total_spent || 0);
            tr.appendChild(spentTd);

            const actTd = document.createElement("td");
            const bookBtn = document.createElement("button");
            bookBtn.type = "button";
            bookBtn.className = "mini-btn";
            bookBtn.textContent = "+ New Booking";
            bookBtn.addEventListener("click", () => {
                document.getElementById("farmer-name").value = f.name || "";
                document.getElementById("farmer-phone").value = f.phone || "";
                document.getElementById("farmer-address").value = f.address || "";
                document.getElementById("farmer-district").value = f.district || "";
                document.getElementById("farmer-panchayat").value = f.panchayat || "";
                document.getElementById("farmer-village").value = f.village || "";
                document.getElementById("farmer-pin").value = f.pin_code || "";
                showPage("booking");
            });
            actTd.appendChild(bookBtn);
            tr.appendChild(actTd);

            tbody.appendChild(tr);
        });
    }

    document.getElementById("farmer-search").addEventListener("input", renderFarmers);

    // -------------------------------------------------------------------------
    // Data Loaders
    // -------------------------------------------------------------------------

    async function loadStats() {
        const resp = await fetch("/api/stats");
        const s = await resp.json();
        document.getElementById("total-calls").textContent = s.total_calls;
        document.getElementById("missed-calls").textContent = s.missed_calls;
        document.getElementById("total-bookings").textContent = s.total_bookings;
        document.getElementById("revenue-sub").textContent = `${formatINR(s.total_revenue)} total rental value`;
        document.getElementById("sms-sent-count").textContent = s.sms_sent;
        document.getElementById("sms-failed-sub").textContent = `${s.sms_failed} failed`;
    }

    async function loadBookings() {
        const resp = await fetch("/api/bookings");
        allBookings = await resp.json();
        renderBookingsTable();
    }

    async function loadCalls() {
        const resp = await fetch("/api/calls");
        allCalls = await resp.json();
        renderCallHistory();
    }

    async function loadSmsHistory() {
        const resp = await fetch("/api/sms");
        allSms = await resp.json();
        renderSmsHistory();
    }

    async function loadFarmers() {
        const resp = await fetch("/api/farmers");
        allFarmers = await resp.json();
        renderFarmers();
    }

    async function refreshCallsAndStats() {
        await Promise.all([loadCalls(), loadStats()]);
    }

    async function refreshAll() {
        await Promise.all([
            loadStats(),
            loadBookings(),
            loadCalls(),
            loadSmsHistory(),
            loadFarmers(),
            pollLiveCalls(),
        ]);
    }

    // Boot
    loadConfigStatus();
    loadEquipment().then(() => refreshAll());
    showPage("overview");

    // Real-time queue polling (every 2 seconds) & live timer tick (every 1 second)
    setInterval(pollLiveCalls, 2000);
    setInterval(updateLiveTimers, 1000);
});
