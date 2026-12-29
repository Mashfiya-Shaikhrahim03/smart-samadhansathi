import { api, esc, toast } from "../api.js";
import { I18N } from "../i18n.js";

export function renderHome(container, ctx) {
  const t = I18N[ctx.lang] || I18N.English;
  const openShutter = ctx.state.homeShutter || null; // null | 'citizen' | 'staff'
  const staffRole = ctx.state.staffRole || "officer"; // 'officer' | 'admin'
  const authMode = ctx.state.authMode || "login"; // 'login' | 'register'

  container.innerHTML = `
    <div class="container">
      <section class="hero">
        <div class="hero-kicker">● ${esc(t.kicker)}</div>
        <h1>${esc(t.heroTitle)}</h1>
        <p>${esc(t.heroDesc)}</p>
        <div class="hero-actions">
          <button class="btn btn-cream" id="cta-report">${esc(t.ctaReport)} →</button>
          <button class="btn btn-outline-cream" id="cta-track">${esc(t.ctaTrack)}</button>
          <button class="btn btn-outline-cream" id="cta-ext">7-Extension Lab</button>
        </div>
        <div class="hero-metrics">
          <div class="hero-metric"><b>08</b><span>LangGraph Agents</span></div>
          <div class="hero-metric"><b>04</b><span>Languages (EN/MR/HI/TE)</span></div>
          <div class="hero-metric"><b>07</b><span>HackFusion Extensions</span></div>
          <div class="hero-metric"><b>${esc(ctx.health?.active_policy || "V1")}</b><span>Active Live Policy</span></div>
        </div>
      </section>

      <div class="section-head" id="portals">
        <h2>${esc(t.accessTitle)}</h2>
        <span class="sub">${esc(t.accessSub)}</span>
      </div>

      <div class="shutter-grid">
        <div class="shutter-tile ${openShutter === "citizen" ? "open" : ""}" id="tile-citizen" role="button" tabindex="0">
          <div>
            <div class="eyebrow">PORTAL / 01 · PUBLIC</div>
            <h3>${esc(t.citTitle)}</h3>
            <p>${esc(t.citDesc)}</p>
          </div>
          <div class="shutter-chevron">${openShutter === "citizen" ? `${esc(t.closeShutter)} ↑` : `${esc(t.openShutter)} ↓`}</div>
        </div>

        <div class="shutter-tile ${openShutter === "staff" ? "open" : ""}" id="tile-staff" role="button" tabindex="0">
          <div>
            <div class="eyebrow">PORTAL / 02 · AUTHORIZED STAFF</div>
            <h3>${esc(t.staffTitle)}</h3>
            <p>${esc(t.staffDesc)}</p>
          </div>
          <div class="shutter-chevron">${openShutter === "staff" ? `${esc(t.closeShutter)} ↑` : `${esc(t.openShutter)} ↓`}</div>
        </div>
      </div>

      <!-- Animated Citizen Shutter -->
      <div class="shutter-drawer ${openShutter === "citizen" ? "open" : ""}">
        <div class="shutter-inner">
          <div class="row-between mb-2">
            <div>
              <div class="mono muted" style="font-size:11px;letter-spacing:.1em;">CITIZEN ACCESS SHUTTER</div>
              <h3 style="margin:2px 0 0;">Citizen Sign In / Register</h3>
            </div>
            <button class="btn btn-sm btn-secondary" id="demo-citizen-btn">Enter Demo Citizen →</button>
          </div>
          <div class="tabs">
            <button class="tab-btn ${authMode === "login" ? "active" : ""}" data-authmode="login">Sign in</button>
            <button class="tab-btn ${authMode === "register" ? "active" : ""}" data-authmode="register">Create account</button>
          </div>
          <form id="citizen-auth-form">
            ${authMode === "register" ? `<div class="field"><label>Full Name</label><input class="input" name="full_name" required placeholder="Your full name" /></div>` : ""}
            <div class="field"><label>Email Address</label><input class="input" name="email" type="email" required placeholder="citizen@example.com" /></div>
            <div class="field"><label>Password</label><input class="input" name="password" type="password" required minlength="8" placeholder="••••••••" /></div>
            <button class="btn btn-primary btn-block" type="submit">${authMode === "login" ? "Sign in to Citizen Portal" : "Create Citizen Account"}</button>
          </form>
        </div>
      </div>

      <!-- Animated Staff Shutter (Officer OR Admin) -->
      <div class="shutter-drawer ${openShutter === "staff" ? "open" : ""}">
        <div class="shutter-inner">
          <div class="row-between mb-2">
            <div>
              <div class="mono muted" style="font-size:11px;letter-spacing:.1em;">STAFF ACCESS SHUTTER · SELECT ROLE</div>
              <h3 style="margin:2px 0 0;">${staffRole === "officer" ? "Department Officer" : "System Administrator"}</h3>
            </div>
            <button class="btn btn-sm btn-secondary" id="demo-staff-btn">Enter Demo ${staffRole === "officer" ? "Officer" : "Admin"} →</button>
          </div>

          <div class="role-switch">
            <button type="button" class="${staffRole === "officer" ? "active" : ""}" data-srole="officer">Department Officer</button>
            <button type="button" class="${staffRole === "admin" ? "active" : ""}" data-srole="admin">System Administrator</button>
          </div>

          <div class="tabs">
            <button class="tab-btn ${authMode === "login" ? "active" : ""}" data-authmode="login">Sign in</button>
            <button class="tab-btn ${authMode === "register" ? "active" : ""}" data-authmode="register">${staffRole === "officer" ? "Request Access" : "Create Admin"}</button>
          </div>

          <form id="staff-auth-form">
            ${authMode === "register" ? `<div class="field"><label>Full Name</label><input class="input" name="full_name" required placeholder="Official full name" /></div>` : ""}
            <div class="field"><label>Official Email</label><input class="input" name="email" type="email" required placeholder="${staffRole === "officer" ? "officer@dept.gov.in" : "admin@samadhansathi.gov.in"}" /></div>
            <div class="field"><label>Password</label><input class="input" name="password" type="password" required minlength="8" placeholder="••••••••" /></div>
            ${authMode === "register" && staffRole === "officer" ? `
              <div class="form-row">
                <div class="field"><label>Officer ID</label><input class="input" name="officer_id" required placeholder="DEMO-WAT-001" /></div>
                <div class="field"><label>Department</label>
                  <select class="select" name="department">
                    <option>Water Supply Department</option>
                    <option>Public Works Department</option>
                    <option>Electricity Distribution Department</option>
                    <option>Sanitation Department</option>
                    <option>Road Inspection Cell</option>
                    <option>Water Operations Cell</option>
                  </select>
                </div>
              </div>
            ` : ""}
            ${authMode === "register" && staffRole === "admin" ? `
              <div class="field"><label>Admin Setup Key</label><input class="input" name="setup_key" type="password" required placeholder="ADMIN_SETUP_KEY from secrets" /></div>
            ` : ""}
            <button class="btn btn-primary btn-block" type="submit">
              ${authMode === "login" ? `Sign in as ${staffRole === "officer" ? "Officer" : "Administrator"}` : staffRole === "officer" ? "Submit Officer Request" : "Create Admin Account"}
            </button>
          </form>
        </div>
      </div>

      <!-- 3-Step Flow -->
      <div class="section-head">
        <h2>How JanMitra AI Coordinates</h2>
        <span class="sub">From Citizen Voice to Verified Accountability</span>
      </div>
      <div class="grid-3">
        <div class="step-card">
          <div class="step-num">STEP 01 · TELL US</div>
          <h4>Conversational Intake</h4>
          <p>Speak or type naturally in Marathi, Hindi, Telugu, or English. The AI asks targeted follow-ups and drafts a structured complaint for your explicit confirmation.</p>
        </div>
        <div class="step-card">
          <div class="step-num">STEP 02 · COORDINATE</div>
          <h4>Policy-Gated Routing</h4>
          <p>8 LangGraph agents classify, retrieve cited precedents, link duplicates, enforce live V1–V4 rules, block prompt injection, and create linked department tasks.</p>
        </div>
        <div class="step-card">
          <div class="step-num">STEP 03 · VERIFY &amp; TRACK</div>
          <h4>Evidence &amp; Escalation</h4>
          <p>Officers verify repairs with photo anti-spoofing checks. Citizens confirm closure or dispute to reopen and escalate the same ID automatically.</p>
        </div>
      </div>

      <!-- 4 Standards -->
      <div class="section-head">
        <h2>Responsible AI Standards</h2>
        <span class="sub">Enforced in Deterministic Code</span>
      </div>
      <div class="grid-4">
        <div class="step-card"><div class="step-num">RULE 01</div><h4>No AI Auto-Rejection</h4><p>AI proposes routing & priority; sensitive or ambiguous cases always require an authorized human.</p></div>
        <div class="step-card"><div class="step-num">RULE 02</div><h4>Identity Protection</h4><p>Phone numbers, emails, Aadhaar, and PAN are masked in alerts, UI previews, and traces.</p></div>
        <div class="step-card"><div class="step-num">RULE 03</div><h4>Duplicates Preserved</h4><p>Related complaints are linked without ever deleting or merging an individual citizen's ID.</p></div>
        <div class="step-card"><div class="step-num">RULE 04</div><h4>Full Observability</h4><p>Every run logs structured steps, rule IDs, RAG citations, and tool outputs — zero hidden reasoning.</p></div>
      </div>

      <div class="alert alert-info mt-4">
        <b>Demo &amp; Privacy Notice:</b> ${esc(t.demoNotice)} All webhooks, emails, and notifications use local mock adapters.
      </div>
    </div>
    <footer class="footer">
      <b>JanMitra AI · Smart SamadhanSathi</b><br>
      Team SPARTANS · HackFusion 4.0 · Government of Maharashtra (Nanded District Demo)<br>
      <span>All 7 required extensions active · Built with FastAPI, LangGraph &amp; Black/Cream Editorial UI</span>
    </footer>
  `;

  // Wire navigation CTAs
  container.querySelector("#cta-report")?.addEventListener("click", () => ctx.navigate("citizen"));
  container.querySelector("#cta-track")?.addEventListener("click", () => ctx.navigate("citizen"));
  container.querySelector("#cta-ext")?.addEventListener("click", () => ctx.navigate("extensions"));

  // Toggle shutters
  const toggleShutter = (which) => {
    ctx.state.homeShutter = ctx.state.homeShutter === which ? null : which;
    ctx.state.authMode = "login";
    ctx.rerender();
  };
  container.querySelector("#tile-citizen")?.addEventListener("click", () => toggleShutter("citizen"));
  container.querySelector("#tile-staff")?.addEventListener("click", () => toggleShutter("staff"));

  // Staff role switch inside shutter
  container.querySelectorAll("[data-srole]").forEach((btn) => {
    btn.addEventListener("click", () => {
      ctx.state.staffRole = btn.dataset.srole;
      ctx.state.authMode = "login";
      ctx.rerender();
    });
  });

  // Login / Register tabs
  container.querySelectorAll("[data-authmode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      ctx.state.authMode = btn.dataset.authmode;
      ctx.rerender();
    });
  });

  // Demo quick-entry buttons (clear labelled demo sessions)
  container.querySelector("#demo-citizen-btn")?.addEventListener("click", () => {
    ctx.state.user = { role: "citizen", full_name: "Demo Citizen (Nanded)", id: "cit-demo-01" };
    toast("Entered Citizen Portal (demo mode)");
    ctx.navigate("citizen");
  });
  container.querySelector("#demo-staff-btn")?.addEventListener("click", () => {
    if (staffRole === "officer") {
      ctx.state.user = { role: "officer", full_name: "Demo Duty Officer", department: "Water Supply Department", id: "off-demo-01" };
      toast("Entered Officer Command Center (demo mode)");
      ctx.navigate("officer");
    } else {
      ctx.state.user = { role: "admin", full_name: "Demo System Administrator", id: "adm-demo-01" };
      toast("Entered Admin & Analytics Console (demo mode)");
      ctx.navigate("admin");
    }
  });

  // Real auth form submission against Supabase-backed FastAPI endpoints
  container.querySelector("#citizen-auth-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = Object.fromEntries(new FormData(e.target));
    try {
      const endpoint = authMode === "login" ? "/api/v1/auth/login" : "/api/v1/auth/register";
      const res = await api(endpoint, { method: "POST", body: { ...fd, role: "citizen" } });
      if (res.success) {
        toast(res.message || "Signed in successfully!");
        if (authMode === "login") {
          ctx.state.user = res.user;
          ctx.navigate("citizen");
        } else {
          ctx.state.authMode = "login";
          ctx.rerender();
        }
      } else {
        toast(res.message || "Authentication failed", "err");
      }
    } catch (err) {
      toast(err.message, "err");
    }
  });

  container.querySelector("#staff-auth-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = Object.fromEntries(new FormData(e.target));
    try {
      const endpoint = authMode === "login" ? "/api/v1/auth/login" : "/api/v1/auth/register";
      const res = await api(endpoint, { method: "POST", body: { ...fd, role: staffRole } });
      if (res.success) {
        toast(res.message || "Signed in successfully!");
        if (authMode === "login") {
          ctx.state.user = res.user;
          ctx.navigate(staffRole === "admin" ? "admin" : "officer");
        } else {
          ctx.state.authMode = "login";
          ctx.rerender();
        }
      } else {
        toast(res.message || "Authentication failed", "err");
      }
    } catch (err) {
      toast(err.message, "err");
    }
  });
}
