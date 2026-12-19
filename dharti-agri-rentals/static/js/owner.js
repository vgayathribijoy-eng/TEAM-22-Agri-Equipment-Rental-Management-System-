/* Owner Dashboard JS: Today/Week/Season P&L, pure-SVG charts, utilization, village dues, sharing */

(function () {
  const state = {
    period: "season",
    season: "all",
    shareLang: "en",
    data: null,
  };

  async function loadSummary() {
    const url = `/api/owner/summary?period=${encodeURIComponent(state.period)}&season=${encodeURIComponent(state.season)}`;
    const data = await Dharti.api(url);
    state.data = data;

    document.getElementById("owner-period-label").textContent = `${data.period_label} • ${data.date_range.start} to ${data.date_range.end}`;

    const k = data.kpis;
    document.getElementById("ok-income").textContent = Dharti.inr(k.total_rental_income);
    document.getElementById("ok-jobs").textContent = `${k.total_bookings} job(s) • ${k.total_acres} acres`;
    document.getElementById("ok-cost").textContent = Dharti.inr(k.total_running_cost);
    const profEl = document.getElementById("ok-profit");
    profEl.textContent = Dharti.inr(k.net_profit);
    profEl.style.color = k.net_profit >= 0 ? "var(--green)" : "var(--red)";
    document.getElementById("ok-collected").textContent = `Collected: ${Dharti.inr(k.total_collected)}`;
    document.getElementById("ok-util").textContent = `${k.avg_utilization_pct}%`;
    document.getElementById("ok-hours").textContent = `${k.total_machine_hours} machine hrs logged`;
    document.getElementById("ok-owed").textContent = Dharti.inr(k.total_owed_all_villages);
    document.getElementById("ok-villages-count").textContent = `Across ${data.village_dues.length} village(s)`;
    document.getElementById("total-owed-badge").textContent = `${Dharti.inr(k.total_owed_all_villages)} owed`;

    renderCategoryChart(data.categories);
    renderVillageChart(data.village_dues);
    renderMachinesTable();
    renderVillagesTable(data.village_dues);
    renderExpenseBreakdown(data.expense_breakdown);
    updateShareBox();

    document.getElementById("btn-export-csv").href =
      `/api/owner/export.csv?period=${encodeURIComponent(state.period)}&season=${encodeURIComponent(state.season)}`;
  }

  function renderCategoryChart(cats) {
    const el = document.getElementById("chart-category");
    if (!cats.length) {
      el.innerHTML = `<div class="empty-state">No data for this period.</div>`;
      return;
    }
    const maxVal = Math.max(1000, ...cats.map((c) => Math.max(c.income, c.running_cost)));
    const barH = 26;
    const rowH = 54;
    const svgH = cats.length * rowH + 34;
    const chartW = 360;
    const leftPad = 128;

    let body = "";
    cats.forEach((c, idx) => {
      const y = idx * rowH + 10;
      const incW = Math.max(2, (c.income / maxVal) * (chartW - 20));
      const costW = Math.max(2, (c.running_cost / maxVal) * (chartW - 20));
      body += `
        <text x="0" y="${y + 15}" font-size="12" font-weight="600" fill="var(--text)">${Dharti.esc(Dharti.categoryLabel(c.category))}</text>
        <text x="0" y="${y + 30}" font-size="10.5" fill="var(--text-muted)">${c.jobs} job(s) • ${c.utilization_pct}% busy</text>
        <rect x="${leftPad}" y="${y + 2}" width="${incW.toFixed(1)}" height="14" rx="3" fill="var(--chart-income)"></rect>
        <text x="${(leftPad + incW + 6).toFixed(1)}" y="${y + 13}" font-size="10.5" font-weight="700" fill="var(--chart-income)">${Dharti.inr(c.income)}</text>
        <rect x="${leftPad}" y="${y + 20}" width="${costW.toFixed(1)}" height="12" rx="3" fill="var(--chart-cost)"></rect>
        <text x="${(leftPad + costW + 6).toFixed(1)}" y="${y + 30}" font-size="10" fill="var(--chart-cost-text)">${Dharti.inr(c.running_cost)}</text>
      `;
    });

    el.innerHTML = `
      <div class="legend-row" style="margin-bottom:8px;">
        <span><span class="legend-dot" style="background:var(--chart-income);"></span>Rental Income</span>
        <span><span class="legend-dot" style="background:var(--chart-cost);"></span>Running Cost</span>
      </div>
      <svg viewBox="0 0 ${leftPad + chartW + 70} ${svgH}" width="100%" style="max-height:360px;">${body}</svg>
    `;
  }

  function renderVillageChart(villages) {
    const el = document.getElementById("chart-villages");
    const top = villages.slice(0, 7);
    if (!top.length) {
      el.innerHTML = `<div class="empty-state">All village accounts are completely settled!</div>`;
      return;
    }
    const maxVal = Math.max(1000, ...top.map((v) => v.amount_owed));
    const rowH = 38;
    const svgH = top.length * rowH + 12;
    const leftPad = 115;
    const chartW = 300;

    const bars = top.map((v, idx) => {
      const y = idx * rowH + 6;
      const w = Math.max(4, (v.amount_owed / maxVal) * chartW);
      return `
        <text x="0" y="${y + 18}" font-size="12" font-weight="600" fill="var(--text)">${Dharti.esc(v.village_name)}</text>
        <rect x="${leftPad}" y="${y + 5}" width="${w.toFixed(1)}" height="18" rx="4" fill="var(--chart-owed)"></rect>
        <text x="${(leftPad + w + 6).toFixed(1)}" y="${y + 18}" font-size="11" font-weight="700" fill="var(--chart-owed-text)">${Dharti.inr(v.amount_owed)}</text>
      `;
    }).join("");

    el.innerHTML = `<svg viewBox="0 0 ${leftPad + chartW + 85} ${svgH}" width="100%" style="max-height:320px;">${bars}</svg>`;
  }

  function renderMachinesTable() {
    if (!state.data) return;
    const cat = document.getElementById("machine-cat-filter").value;
    const rows = cat ? state.data.machines.filter((m) => m.category === cat) : state.data.machines;
    const wrap = document.getElementById("owner-machines-wrap");
    wrap.dataset.page = "1";
    Dharti.paginateTable(wrap, rows, (pageRows) => `<table>
      <thead><tr>
        <th>Code</th><th>Machine / Tool</th><th>Category</th><th class="num">Jobs</th>
        <th class="num">Income</th><th class="num">Running Cost</th><th class="num">Net Profit</th>
        <th class="num">Hours Busy</th><th>Utilization</th>
      </tr></thead>
      <tbody>
        ${pageRows.map((m) => {
          const fillCls = m.utilization_pct >= 60 ? "high" : m.utilization_pct < 15 ? "low" : "";
          return `<tr>
            <td><strong>${Dharti.esc(m.unit_code)}</strong></td>
            <td>${Dharti.esc(m.name)}</td>
            <td>${Dharti.esc(Dharti.categoryLabel(m.category))}</td>
            <td class="num">${m.jobs}</td>
            <td class="num"><strong>${Dharti.inr(m.income)}</strong></td>
            <td class="num" style="color:var(--accent-hover);">${Dharti.inr(m.running_cost)}</td>
            <td class="num" style="color:${m.net_profit >= 0 ? "var(--green)" : "var(--red)"};font-weight:700;">${Dharti.inr(m.net_profit)}</td>
            <td class="num">${m.booked_hours}h${m.coupled_hours > 0 ? `<br><span class="field-hint">${m.coupled_hours}h towing</span>` : ""}</td>
            <td>
              <div class="flex" style="align-items:center;gap:8px;">
                <div class="util-bar"><div class="util-fill ${fillCls}" style="width:${m.utilization_pct}%;"></div></div>
                <span style="font-size:0.78rem;font-weight:700;min-width:38px;">${m.utilization_pct}%</span>
              </div>
            </td>
          </tr>`;
        }).join("")}
      </tbody>
    </table>`, 10);
  }

  function renderVillagesTable(dues) {
    const wrap = document.getElementById("owner-villages-wrap");
    if (!dues.length) {
      wrap.innerHTML = `<div class="empty-state">No pending village dues!</div>`;
      return;
    }
    Dharti.paginateTable(wrap, dues, (pageRows) => `<table>
      <thead><tr><th>Village</th><th class="num">Unpaid Farmers</th><th class="num">Jobs</th><th class="num">Amount Owed</th><th>Oldest Due</th><th class="no-print">Action</th></tr></thead>
      <tbody>
        ${pageRows.map((v) => `<tr>
          <td><strong>${Dharti.esc(v.village_name)}</strong><br><span class="field-hint">${Dharti.esc(v.tehsil)}</span></td>
          <td class="num">${v.unpaid_farmers}</td>
          <td class="num">${v.unpaid_jobs}</td>
          <td class="num" style="color:var(--red);font-weight:700;">${Dharti.inr(v.amount_owed)}</td>
          <td>${Dharti.fmtDate(v.oldest_due_date)}</td>
          <td class="no-print">
            <button class="btn btn-accent btn-sm" onclick="remindVillage(${v.village_id}, '${Dharti.esc(v.village_name)}')">Remind Village</button>
          </td>
        </tr>`).join("")}
      </tbody>
    </table>`, 10);
  }

  window.remindVillage = async function (villageId, name) {
    try {
      const res = await Dharti.api("/api/reminders/send", { method: "POST", body: { village_id: villageId } });
      Dharti.toast(`Sent ${res.sent_count} Hindi reminder(s) to ${name}.`, "success");
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  function renderExpenseBreakdown(items) {
    const wrap = document.getElementById("expense-breakdown-wrap");
    if (!items.length) {
      wrap.innerHTML = `<span class="muted">No running costs recorded in this period.</span>`;
      return;
    }
    wrap.innerHTML = items.map((i) => `
      <div class="flex-between" style="padding:5px 0;border-bottom:1px solid var(--border);">
        <span>${Dharti.esc(Dharti.expenseLabel(i.category))}</span>
        <strong>${Dharti.inr(i.amount)}</strong>
      </div>
    `).join("");
  }

  function updateShareBox() {
    if (!state.data) return;
    const isHi = state.shareLang === "hi";
    document.getElementById("share-preview").value = isHi ? state.data.share.text_hi : state.data.share.text_en;
    document.getElementById("btn-whatsapp-share").href = isHi ? state.data.share.whatsapp_hi : state.data.share.whatsapp_en;
  }

  // Events
  document.querySelectorAll("#period-toggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#period-toggle button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.period = btn.dataset.period;
      loadSummary();
    });
  });

  document.getElementById("season-filter").addEventListener("change", (e) => {
    state.season = e.target.value;
    loadSummary();
  });

  document.getElementById("machine-cat-filter").addEventListener("change", renderMachinesTable);

  document.querySelectorAll("#share-lang-toggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#share-lang-toggle button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.shareLang = btn.dataset.lang;
      updateShareBox();
    });
  });

  document.getElementById("btn-copy-share").addEventListener("click", async () => {
    const txt = document.getElementById("share-preview").value;
    try {
      await navigator.clipboard.writeText(txt);
      Dharti.toast("Summary copied! Ready to paste in WhatsApp or email.", "success");
    } catch {
      document.getElementById("share-preview").select();
      document.execCommand("copy");
      Dharti.toast("Summary copied!", "success");
    }
  });

  loadSummary().catch((err) => Dharti.toast(err.message, "error"));
})();
