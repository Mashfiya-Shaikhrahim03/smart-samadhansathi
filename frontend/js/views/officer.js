import { api, badgeForPriority, badgeForStatus, esc, toast } from "../api.js";

export async function renderOfficer(container, ctx) {
  const s = ctx.state;
  s.offFilter = s.offFilter || { status: "", priority: "", search: "", onlySensitive: false };

  const params = new URLSearchParams();
  if (s.offFilter.status) params.set("status", s.offFilter.status);
  if (s.offFilter.priority) params.set("priority", s.offFilter.priority);
  if (s.offFilter.search) params.set("search", s.offFilter.search);
  if (s.offFilter.onlySensitive) params.set("only_sensitive", "true");

  let data = { cases: [], active_policy: "V1" };
  try {
    data = await api(`/api/v1/officer/queue?${params.toString()}`);
  } catch (e) {
    toast(e.message, "err");
  }
  const cases = data.cases || [];
  const openCount = cases.filter((c) => ["Submitted", "In Progress", "Reopened"].includes(c.status)).length;
  const revCount = cases.filter((c) => c.requires_human_review).length;
  const escCount = cases.filter((c) => c.escalation_level > 0).length;
  const sensCount = cases.filter((c) => c.sensitive || c.identity_hiding).length;
  const resCount = cases.filter((c) => ["Resolved", "Closed"].includes(c.status)).length;

  container.innerHTML = `
    <div class="shell">
      <aside class="sidebar">
        <div class="sidebar-section">Command Center</div>
        <button class="side-btn active">📋 Grievance Queue</button>
        <button class="side-btn" id="off-ext">🧪 Tasks, Photos &amp; Hotspots</button>
        <button class="side-btn" id="off-obs">🔍 8-Agent Trace Explorer</button>
        <button class="side-btn" id="off-adm">📊 Admin &amp; Live Policy</button>
        <div class="sidebar-section">Session</div>
        <button class="side-btn" id="off-home">← Back to Home</button>
      </aside>
      <main class="workspace-main">
        <div class="row-between mb-3">
          <div>
            <div class="mono muted" style="font-size:11px;letter-spacing:.12em;">OFFICER COMMAND CENTER · POLICY ${esc(data.active_policy)}</div>
            <h1 style="margin:2px 0 0;font-size:28px;">Department Action Queue</h1>
          </div>
          <span class="badge badge-black">Citizen Identities Masked</span>
        </div>

        <div class="kpi-grid">
          <div class="kpi"><div class="kpi-label">Open Cases</div><div class="kpi-val">${openCount}</div></div>
          <div class="kpi"><div class="kpi-label">Human Review</div><div class="kpi-val">${revCount}</div></div>
          <div class="kpi"><div class="kpi-label">Protected</div><div class="kpi-val">${sensCount}</div></div>
          <div class="kpi dark"><div class="kpi-label">Escalated</div><div class="kpi-val">${escCount}</div></div>
          <div class="kpi"><div class="kpi-label">Resolved</div><div class="kpi-val">${resCount}</div></div>
        </div>

        <div class="card-soft mb-3">
          <div class="gap-2" style="width:100%;">
            <input class="input" id="off-search" style="max-width:260px;" placeholder="Search ID, area, text…" value="${esc(s.offFilter.search)}" />
            <select class="select" id="off-status" style="max-width:170px;">
              <option value="">All statuses</option>
              ${["Submitted", "In Progress", "Reopened", "Resolved", "Closed"].map((st) => `<option ${s.offFilter.status === st ? "selected" : ""}>${st}</option>`).join("")}
            </select>
            <select class="select" id="off-prio" style="max-width:160px;">
              <option value="">All priorities</option>
              ${["CRITICAL", "HIGH", "MEDIUM", "LOW"].map((p) => `<option ${s.offFilter.priority === p ? "selected" : ""}>${p}</option>`).join("")}
            </select>
            <label style="display:flex;align-items:center;gap:6px;font-size:13px;cursor:pointer;">
              <input type="checkbox" id="off-sens" ${s.offFilter.onlySensitive ? "checked" : ""} /> Protected only
            </label>
            <button class="btn btn-sm btn-primary" id="off-apply">Filter</button>
          </div>
        </div>

        <div class="table-wrap">
          <table class="bc-table">
            <thead>
              <tr><th>Case ID</th><th>Category &amp; Area</th><th>Priority</th><th>Effective Dept</th><th>Due Date</th><th>Escalation</th><th>Status</th></tr>
            </thead>
            <tbody>
              ${cases.length === 0 ? `<tr><td colspan="7" style="text-align:center;padding:30px;">No complaints match the current filters.</td></tr>` : cases.map((c) => `
                <tr class="clickable" data-open="${esc(c.case_id)}">
                  <td class="mono"><b>${esc(c.case_id)}</b>${c.sensitive || c.identity_hiding ? `<div class="badge badge-err mt-2" style="font-size:10px;">PROTECTED</div>` : ""}</td>
                  <td><b>${esc(c.subcategory || c.category_id)}</b><div class="muted" style="font-size:12px;">${esc(c.locality)}, ${esc(c.taluka)}</div></td>
                  <td>${badgeForPriority(c.priority)}</td>
                  <td>${esc(c.effective_department_id)}<div class="muted" style="font-size:12px;">${esc(c.effective_department)}</div></td>
                  <td class="mono">${esc(c.due_date || "—")}</td>
                  <td>L${c.escalation_level}${c.needs_human_intervention ? ` <span class="badge badge-err">FLAGGED</span>` : ""}</td>
                  <td>${badgeForStatus(c.status)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </main>
    </div>
    <div id="drawer-mount"></div>
  `;

  container.querySelector("#off-ext")?.addEventListener("click", () => ctx.navigate("extensions"));
  container.querySelector("#off-obs")?.addEventListener("click", () => ctx.navigate("observability"));
  container.querySelector("#off-adm")?.addEventListener("click", () => ctx.navigate("admin"));
  container.querySelector("#off-home")?.addEventListener("click", () => ctx.navigate("home"));

  container.querySelector("#off-apply")?.addEventListener("click", () => {
    s.offFilter = {
      search: container.querySelector("#off-search").value,
      status: container.querySelector("#off-status").value,
      priority: container.querySelector("#off-prio").value,
      onlySensitive: container.querySelector("#off-sens").checked,
    };
    ctx.rerender();
  });

  container.querySelectorAll("[data-open]").forEach((row) =>
    row.addEventListener("click", () => openCaseDrawer(container.querySelector("#drawer-mount"), row.dataset.open, ctx))
  );
}

async function openCaseDrawer(mount, caseId, ctx) {
  let detail;
  try {
    detail = await api(`/api/v1/grievances/${caseId}`);
  } catch (e) {
    toast(e.message, "err");
    return;
  }
  const c = detail.case;
  const tasks = detail.tasks || [];
  mount.innerHTML = `
    <div class="drawer-backdrop" id="dr-bg">
      <div class="drawer">
        <div class="row-between mb-2">
          <div>
            <div class="mono muted" style="font-size:11px;">CASE DETAIL · POLICY ${esc(c.policy_version)}</div>
            <h2 style="margin:2px 0 0;">${esc(c.case_id)}</h2>
          </div>
          <button class="btn btn-sm btn-secondary" id="dr-close">✕ Close</button>
        </div>

        <div class="gap-2 mb-3">
          ${badgeForStatus(c.status)}
          ${badgeForPriority(c.priority)}
          ${c.requires_human_review ? `<span class="badge badge-warn">HUMAN REVIEW</span>` : ""}
          ${c.needs_human_intervention ? `<span class="badge badge-err">HUMAN INTERVENTION</span>` : ""}
        </div>

        <div class="card-soft mb-2">
          <div class="mono muted" style="font-size:11px;">COMPLAINT REPORT (PII MASKED)</div>
          <p style="margin:6px 0 0;">${esc(c.complaint_text)}</p>
        </div>

        <div class="card-soft mb-2">
          <div><b>Department:</b> ${esc(c.effective_department_id)} · ${esc(c.effective_department)}</div>
          <div><b>Assigned Owner:</b> ${esc(c.escalation_owner || c.effective_owner)}</div>
          <div><b>Original Submitted:</b> <span class="mono">${esc(c.original_submitted_on)}</span> (preserved across updates)</div>
          <div><b>Due Date:</b> <span class="mono">${esc(c.due_date)}</span> (${c.effective_sla_days}d SLA · Evidence: <code>${esc(c.evidence_mode)}</code>)</div>
          <div><b>Escalation Timers:</b> Sup ${c.supervisor_hours}h | Sen ${c.senior_hours}h</div>
          <div class="mt-2 muted" style="font-size:12px;"><b>Policy Gate Reason:</b> ${esc(c.review_reason)}</div>
        </div>

        ${tasks.length ? `
          <div class="card-soft mb-2">
            <b>Linked Department Tasks (${tasks.length})</b>
            ${tasks.map((t) => `<div style="font-size:12.5px;margin-top:6px;">• <code>${esc(t.task_id)}</code> ${esc(t.title)} — ${badgeForStatus(t.status)} <span class="muted">(${esc(t.readiness)})</span></div>`).join("")}
          </div>
        ` : ""}

        <div class="card-soft mb-3">
          <b>Take Officer Action</b>
          <textarea class="textarea mt-2" id="dr-note" placeholder="Record action taken or officer note…"></textarea>
          <div class="gap-2 mt-2">
            <button class="btn btn-sm btn-secondary" data-act="start">Mark In Progress</button>
            <button class="btn btn-sm btn-ok" data-act="resolve">Mark Resolved</button>
            <button class="btn btn-sm btn-danger" data-act="escalate">Escalate Up</button>
          </div>
        </div>

        <h4 style="margin:12px 0 6px;">Immutable Audit Timeline</h4>
        <div class="timeline">
          ${(c.history || []).map((h) => `
            <div class="tl-item">
              <div class="row-between"><b>${esc(h.event)}</b><span class="mono muted" style="font-size:11px;">${esc((h.at || "").slice(0, 16))}</span></div>
              <div class="soft" style="margin-top:3px;">${esc(h.details || "")}</div>
              <div class="muted" style="font-size:11px;margin-top:2px;">Actor: ${esc(h.actor || "system")}</div>
            </div>
          `).join("")}
        </div>
      </div>
    </div>
  `;

  mount.querySelector("#dr-close")?.addEventListener("click", () => { mount.innerHTML = ""; });
  mount.querySelector("#dr-bg")?.addEventListener("click", (e) => { if (e.target.id === "dr-bg") mount.innerHTML = ""; });
  mount.querySelectorAll("[data-act]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const note = mount.querySelector("#dr-note").value;
      try {
        const res = await api(`/api/v1/grievances/${caseId}/actions`, {
          method: "POST",
          body: { action: btn.dataset.act, actor: ctx.state.user?.full_name || "Department Officer", note },
        });
        toast(res.message || "Action recorded", res.success === false ? "err" : "ok");
        mount.innerHTML = "";
        ctx.rerender();
      } catch (err) {
        toast(err.message, "err");
      }
    })
  );
}
