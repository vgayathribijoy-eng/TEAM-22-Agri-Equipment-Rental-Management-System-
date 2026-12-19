/* Worker Dashboard JS: join any job with flexible day/hours/duration + buy farm supplies */

(function () {
  Dharti.initTabs();

  const els = {
    jobSel: document.getElementById("w-job"),
    date: document.getElementById("w-date"),
    hours: document.getElementById("w-hours"),
    days: document.getElementById("w-days"),
    notes: document.getElementById("w-notes"),
    submitBtn: document.getElementById("w-submit-btn"),
    openJobsWrap: document.getElementById("w-open-jobs-wrap"),
    myJobsWrap: document.getElementById("w-my-jobs-wrap"),
  };

  async function loadDashboard() {
    const data = await Dharti.api("/api/worker/dashboard");
    if (!els.date.value) els.date.value = data.today;

    // Populate job dropdown
    els.jobSel.innerHTML = `<option value="">Any / General Farm Work</option>` +
      data.open_jobs.map((j) =>
        `<option value="${j.id}">${Dharti.esc(j.booking_code)} — ${Dharti.esc(j.service_name_en)} (${Dharti.esc(j.village_name)}, ${Dharti.fmtDate(j.booking_date)})</option>`
      ).join("");

    // Open jobs table
    if (!data.open_jobs.length) {
      els.openJobsWrap.innerHTML = `<div class="empty-state">No specific jobs listed right now — you can still submit general availability!</div>`;
    } else {
      Dharti.paginateTable(els.openJobsWrap, data.open_jobs, (rows) => `<table>
        <thead><tr><th>Job #</th><th>Date &amp; Time</th><th>Service &amp; Village</th><th>Crop / Size</th><th>Action</th></tr></thead>
        <tbody>
          ${rows.map((j) => `<tr>
            <td><strong>${Dharti.esc(j.booking_code)}</strong></td>
            <td>${Dharti.fmtDate(j.booking_date)}<br><span class="field-hint">${j.start_time}–${j.end_time}</span></td>
            <td>${Dharti.esc(j.service_name_en)}<br><span class="field-hint">${Dharti.esc(j.village_name)} (${Dharti.esc(j.unit_code)})</span></td>
            <td>${Dharti.esc(j.crop)} • ${j.land_acres} ac</td>
            <td><button type="button" class="btn btn-outline btn-sm" onclick="selectWorkerJob(${j.id}, '${j.booking_date}')">Join This</button></td>
          </tr>`).join("")}
        </tbody>
      </table>`, 10);
    }

    // My joined jobs
    if (!data.my_jobs.length) {
      els.myJobsWrap.innerHTML = `<div class="empty-state">You have not joined any jobs yet.</div>`;
    } else {
      Dharti.paginateTable(els.myJobsWrap, data.my_jobs, (rows) => `<table>
        <thead><tr><th>Job</th><th>Start Day</th><th class="num">Hrs / Day</th><th class="num">How Long</th><th>Notes</th><th>Status</th><th>Action</th></tr></thead>
        <tbody>
          ${rows.map((wj) => `<tr>
            <td><strong>${Dharti.esc(wj.job_title)}</strong></td>
            <td>${Dharti.fmtDate(wj.work_date)}</td>
            <td class="num">${wj.hours_per_day} hr/day</td>
            <td class="num">${wj.duration_days} day(s)</td>
            <td>${Dharti.esc(wj.notes || "—")}</td>
            <td>${Dharti.statusBadge(wj.status)}</td>
            <td>${wj.status !== "cancelled" && wj.status !== "completed"
              ? `<button type="button" class="btn btn-danger btn-sm" onclick="cancelWorkerJob(${wj.id})">Cancel</button>`
              : ""}</td>
          </tr>`).join("")}
        </tbody>
      </table>`, 10);
    }
  }

  window.selectWorkerJob = function (jobId, jobDate) {
    els.jobSel.value = String(jobId);
    if (jobDate) els.date.value = jobDate;
    els.hours.focus();
  };

  window.cancelWorkerJob = async function (id) {
    if (!confirm("Cancel this joined job?")) return;
    try {
      await Dharti.api(`/api/worker/jobs/${id}/cancel`, { method: "POST" });
      Dharti.toast("Job entry cancelled.", "success");
      await loadDashboard();
    } catch (err) {
      Dharti.toast(err.message, "error");
    }
  };

  document.getElementById("worker-join-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    els.submitBtn.disabled = true;
    try {
      const res = await Dharti.api("/api/worker/join", {
        method: "POST",
        body: {
          booking_id: els.jobSel.value ? Number(els.jobSel.value) : null,
          work_date: els.date.value,
          hours_per_day: Number(els.hours.value),
          duration_days: Number(els.days.value),
          notes: els.notes.value.trim(),
        },
      });
      Dharti.toast(res.message, "success");
      els.notes.value = "";
      await loadDashboard();
    } catch (err) {
      Dharti.toast(err.message, "error");
    } finally {
      els.submitBtn.disabled = false;
    }
  });

  loadDashboard().catch((err) => Dharti.toast(err.message, "error"));
})();
