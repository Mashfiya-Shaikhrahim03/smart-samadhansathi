import { api, esc } from "./api.js";
import { I18N } from "./i18n.js";
import { renderAdmin } from "./views/admin.js";
import { renderCitizen } from "./views/citizen.js";
import { renderExtensions } from "./views/extensions.js";
import { renderHome } from "./views/home.js";
import { renderObservability } from "./views/observability.js";
import { renderOfficer } from "./views/officer.js";

const ROUTES = {
  home: renderHome,
  citizen: renderCitizen,
  officer: renderOfficer,
  admin: renderAdmin,
  observability: renderObservability,
  extensions: renderExtensions,
};

function pathToRoute() {
  const p = window.location.pathname.replace(/^\/+|\/+$/g, "").toLowerCase();
  return ROUTES[p] ? p : "home";
}

const ctx = {
  route: pathToRoute(),
  lang: "English",
  health: null,
  state: {},
  navigate(route) {
    if (!ROUTES[route]) route = "home";
    ctx.route = route;
    const url = route === "home" ? "/" : `/${route}`;
    if (window.location.pathname !== url) window.history.pushState({}, "", url);
    render();
    window.scrollTo({ top: 0, behavior: "smooth" });
  },
  rerender() {
    render();
  },
};

window.addEventListener("popstate", () => {
  ctx.route = pathToRoute();
  render();
});

async function loadHealth() {
  try {
    ctx.health = await api("/api/v1/health");
  } catch {
    ctx.health = { status: "offline", active_policy: "V1" };
  }
}

function renderShellChrome() {
  const t = I18N[ctx.lang] || I18N.English;
  const app = document.getElementById("app");
  app.innerHTML = `
    <div class="ribbon">${esc(t.ribbon)}</div>
    <header class="navbar">
      <div class="navbar-inner">
        <div class="brand" id="nav-home">
          <div class="brand-mark">ज</div>
          <div>
            <div class="brand-title">${esc(t.brand)}</div>
            <div class="brand-sub">${esc(t.sub)}</div>
          </div>
        </div>
        <nav class="nav-links" aria-label="Main navigation">
          <button class="nav-btn ${ctx.route === "home" ? "active" : ""}" data-nav="home">Home</button>
          <button class="nav-btn ${ctx.route === "citizen" ? "active" : ""}" data-nav="citizen">Citizen</button>
          <button class="nav-btn ${ctx.route === "officer" ? "active" : ""}" data-nav="officer">Officer</button>
          <button class="nav-btn ${ctx.route === "observability" ? "active" : ""}" data-nav="observability">8-Agent Trace</button>
          <button class="nav-btn ${ctx.route === "extensions" ? "active" : ""}" data-nav="extensions">Extensions</button>
          <button class="nav-btn ${ctx.route === "admin" ? "active" : ""}" data-nav="admin">Admin</button>
          <select class="lang-select" id="global-lang" aria-label="Language">
            ${Object.keys(I18N).map((l) => `<option ${ctx.lang === l ? "selected" : ""}>${l}</option>`).join("")}
          </select>
        </nav>
      </div>
    </header>
    <div id="view-root"></div>
  `;

  app.querySelector("#nav-home")?.addEventListener("click", () => ctx.navigate("home"));
  app.querySelectorAll("[data-nav]").forEach((btn) =>
    btn.addEventListener("click", () => ctx.navigate(btn.dataset.nav))
  );
  app.querySelector("#global-lang")?.addEventListener("change", (e) => {
    ctx.lang = e.target.value;
    render();
  });
  return document.getElementById("view-root");
}

async function render() {
  const viewRoot = renderShellChrome();
  const fn = ROUTES[ctx.route] || renderHome;
  await fn(viewRoot, ctx);
}

(async function boot() {
  await loadHealth();
  await render();
})();
