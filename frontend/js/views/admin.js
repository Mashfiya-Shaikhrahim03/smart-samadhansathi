import { api, badgeForStatus, esc, toast } from "../api.js";

let chartInstances = [];
function destroyCharts() {
  chartInstances.forEach((c) => c.destroy());
  chartInstances = [];
}

export async function renderAdmin(container, ctx) {
  destroyCharts();
  const s = ctx.state;
  s.admTab = s.admTab || "analytics";

  let analytics = { totals: {}, by_department: [], by_status: [], by_priority: [], notification_outbox: [], work_orders: [] };
  let officers = { configured: false, officers: [], directory: [] };
  let secEvents = [];
  try {
    const [a, o, sec] = await Promise.all([
      api("/api/v1/admin/analytics"),
      api("/api/v1/admin/officers"),
      api("/api/v1/security/events"),
    ]);
    analytics = a;
    officers = o;
    secEvents = sec.events || [];
  } catch (e) {
    toast(e.message, "err");
  }

  container.innerHTML = `
    <div class="shell">
      <aside class="sidebar">
        <div class="sidebar-section">Administration</div>
        <button class="side-btn ${s.admTab === "analytics" ? "active" : ""}" data-atab="analytics">📊 Analytics &amp; Overview</button>
        <button class="side-btn ${s.admTab === "officers" ? "active" : ""}" data-atab="officers">🛡️ Officer Approvals</button>
        <button class="side-btn ${s.admTab === "security" ? "active" : ""}" data-atab="security">🔒 Security Audit (${secEvents.length})</button>
        <button class="side-btn ${s.admTab === "outbox" ? "active" : ""}" data-atab="outbox">📨 Work Orders &amp; Outbox</button>
        <div class="sidebar-section">System</div>
        <button class="side-btn" id="adm-to-ext">🧪 Live Policy V1–V4 Lab</button>
        <button class="side-btn" id="adm-to-obs">🔍 8-Agent Traces</button>
        <button class="side-btn" id="adm-home">← Back to Home</button>
      </aside>
      <main class="workspace-main">
        <div class="row-between mb-3">
          <div>
            <div class="mono muted" style="font-size:11px;letter-spacing:.12em;">ADMIN CONSOLE · POLICY ${esc(analytics.active_policy)}</div>
            <h1 style="margin:2px 0 0;font-size:28px;">Governance &amp; Analytics</h1>
          </div>
          <span class="badge badge-warn">Synthetic Demo Data (Nanded)</span>
        </div>
        <div id="adm-body"></div>
      </main>
    </div>
  `;

  container.querySelectorAll("[data-atab]").forEach((b) =>
    b.addEventListener("click", () => { s.admTab = b.dataset.atab; ctx.rerender(); })
  );
  container.querySelector("#adm-to-ext")?.addEventListener("click", () => ctx.navigate("extensions"));
  container.querySelector("#adm-to-obs")?.addEventListener("click", () => ctx.navigate("observability"));
  container.querySelector("#adm-home")?.addEventListener("click", () => ctx.navigate("home"));

  const body = container.querySelector("#adm-body");
  const tot = analytics.totals || {};

  if (s.admTab === "analytics") {
    body.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi"><div class="kpi-label">Total Cases</div><div class="kpi-val">${tot.total || 0}</div></div>
        <div class="kpi"><div class="kpi-label">Open Queue</div><div class="kpi-val">${tot.open || 0}</div></div>
        <div class="kpi"><div class="kpi-label">Human Review</div><div class="kpi-val">${tot.human_review || 0}</div></div>
        <div class="kpi"><div class="kpi-label">Escalated</div><div class="kpi-val">${tot.escalated || 0}</div></div>
        <div class="kpi dark"><div class="kpi-label">Blocked Attacks</div><div class="kpi-val">${tot.security_blocks || 0}</div></div>
      </div>
      <div class="grid-2">
        <div class="chart-card">
          <h4>Department Workload</h4>
          <canvas id="ch-dept" height="220"></canvas>
        </div>
        <div class="chart-card">
          <h4>Cases by Status</h4>
          <canvas id="ch-status" height="220"></canvas>
        </div>
      </div>
    `;
    if (window.Chart) {
      const deptCtx = body.querySelector("#ch-dept")?.getContext("2d");
      if (deptCtx) {
        chartInstances.push(new Chart(deptCtx, {
          type: "bar",
          data: {
            labels: analytics.by_department.map((x) => x.name),
            datasets: [{ label: "Cases", data: analytics.by_department.map((x) => x.count), backgroundColor: "#141311", borderRadius: 5 }],
          },
          options: { responsive: true, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
        }));
      }
      const stCtx = body.querySelector("#ch-status")?.getContext("2d");
      if (stCtx) {
        chartInstances.push(new Chart(stCtx, {
          type: "doughnut",
          data: {
            labels: analytics.by_status.map((x) => x.name),
            datasets: [{ data: analytics.by_status.map((x) => x.count), backgroundColor: ["#0F0F0E", "#6E675B", "#14532D", "#854D0E", "#7F1D1D"] }],
          },
          options: { responsive: true, plugins: { legend: { position: "bottom" } } },
        }));
      }
    }
  } else if (s.admTab === "officers") {
    body.innerHTML = !officers.configured ? `
      <div class="alert alert-warn">Officer directory requires active Supabase connection. Showing read-only info.</div>
    ` : `
      <div class="card mb-3">
        <h3 style="margin:0 0 10px;">Pending &amp; Registered Officers (${officers.officers.length})</h3>
        <div class="table-wrap">
          <table class="bc-table">
            <thead><tr><th>Name</th><th>Email</th><th>Officer ID</th><th>Department</th><th>Status</th><th>Action</th></tr></thead>
            <tbody>
              ${officers.officers.map((o) => `
                <tr>
                  <td><b>${esc(o.full_name)}</b></td>
                  <td>${esc(o.email)}</td>
                  <td class="mono">${esc(o.officer_id || "—")}</td>
                  <td>${esc(o.department)}</td>
                  <td>${badgeForStatus(o.approval_status)}</td>
                  <td>
                    <div class="gap-2">
                      ${o.approval_status !== "approved" ? `<button class="btn btn-sm btn-ok" data-app="${esc(o.id)}" data-st="approved">Approve</button>` : ""}
                      ${o.approval_status !== "rejected" ? `<button class="btn btn-sm btn-danger" data-app="${esc(o.id)}" data-st="rejected">Reject</button>` : ""}
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 10px;">Official Officer Directory (${officers.directory.length})</h3>
        <form id="dir-form" class="gap-2 mb-3">
          <input class="input" name="officer_id" style="max-width:180px;" placeholder="DEMO-NEW-001" required />
          <input class="input" name="full_name" style="max-width:240px;" placeholder="Exact Full Name" required />
          <input class="input" name="department" style="max-width:260px;" placeholder="Department Name" required />
          <button class="btn btn-primary btn-sm" type="submit">Add Record</button>
        </form>
        <div class="table-wrap">
          <table class="bc-table">
            <thead><tr><th>Officer ID</th><th>Full Name</th><th>Department</th><th></th></tr></thead>
            <tbody>
              ${officers.directory.map((d) => `
                <tr>
                  <td class="mono"><b>${esc(d.officer_id)}</b></td>
                  <td>${esc(d.full_name)}</td>
                  <td>${esc(d.department)}</td>
                  <td><button class="btn btn-sm btn-danger" data-del="${esc(d.officer_id)}">Remove</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
    body.querySelectorAll("[data-app]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/v1/admin/officers/${btn.dataset.app}/approval`, { method: "POST", body: { status: btn.dataset.st } });
          toast(`Officer updated to ${btn.dataset.st}`);
          ctx.rerender();
        } catch (err) { toast(err.message, "err"); }
      })
    );
    body.querySelector("#dir-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/v1/admin/directory", { method: "POST", body: Object.fromEntries(new FormData(e.target)) });
        toast("Officer directory updated");
        ctx.rerender();
      } catch (err) { toast(err.message, "err"); }
    });
    body.querySelectorAll("[data-del]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        await api(`/api/v1/admin/directory/${btn.dataset.del}`, { method: "DELETE" });
        toast("Directory record removed");
        ctx.rerender();
      })
    );
  } else if (s.admTab === "security") {
    body.innerHTML = `
      <div class="table-wrap">
        <table class="bc-table">
          <thead><tr><th>ID</th><th>Case</th><th>Threat</th><th>Severity</th><th>Action Taken</th><th>Redacted Excerpt</th></tr></thead>
          <tbody>
            ${secEvents.map((e) => `
              <tr>
                <td class="mono">${e.id}</td>
                <td class="mono">${esc(e.case_id || "—")}</td>
                <td><code>${esc(e.threat_type)}</code></td>
                <td><span class="badge badge-err">${esc(e.severity)}</span></td>
                <td>${esc(e.action_taken)}</td>
                <td class="soft" style="font-size:12px;">${esc(e.masked_excerpt)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  } else {
    body.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <h3 style="margin:0 0 10px;">Mock Work Orders (${analytics.work_orders.length})</h3>
          ${analytics.work_orders.length === 0 ? `<p class="soft">Submit a confirmed complaint to generate a mock work order.</p>` : analytics.work_orders.map((w) => `
            <div class="card-soft mb-2">
              <div class="row-between"><b><code>${esc(w.work_order_id)}</code> · ${esc(w.case_id)}</b>${badgeForStatus(w.status)}</div>
              <div class="muted" style="font-size:12px;">${esc(w.department_name)} · Webhook: <code>${esc(w.webhook_id)}</code></div>
            </div>
          `).join("")}
        </div>
        <div class="card">
          <h3 style="margin:0 0 10px;">Notification Outbox (${analytics.notification_outbox.length})</h3>
          ${analytics.notification_outbox.length === 0 ? `<p class="soft">No simulated notifications queued yet.</p>` : analytics.notification_outbox.map((n) => `
            <div class="card-soft mb-2">
              <div class="row-between"><b>${esc(n.subject)}</b><span class="badge">${esc(n.delivery_status)}</span></div>
              <div class="soft" style="font-size:12px;">${esc(n.body_masked)}</div>
            </div>
          `).join("")}
        </div>
      </div>
    `;
  }
}
