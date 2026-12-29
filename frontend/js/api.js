// Clean REST client for JanMitra AI /api/v1/* endpoints

export async function api(path, options = {}) {
  const opts = {
    headers: { ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...(options.headers || {}) },
    ...options,
  };
  if (opts.body && typeof opts.body === "object" && !(opts.body instanceof FormData)) {
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(path, opts);
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = { message: `HTTP ${res.status}` };
  }
  if (!res.ok) {
    throw new Error(data.detail || data.message || `Request failed (${res.status})`);
  }
  return data;
}

export function toast(message, kind = "ok") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function badgeForPriority(p) {
  const v = String(p || "").toUpperCase();
  if (v === "CRITICAL") return `<span class="badge badge-err">● CRITICAL</span>`;
  if (v === "HIGH") return `<span class="badge badge-warn">● HIGH</span>`;
  if (v === "MEDIUM") return `<span class="badge">● MEDIUM</span>`;
  return `<span class="badge badge-ok">● LOW</span>`;
}

export function badgeForStatus(s) {
  if (s === "Resolved" || s === "Closed" || s === "Completed") return `<span class="badge badge-ok">${esc(s)}</span>`;
  if (s === "Reopened" || s === "Escalated" || s === "Blocked") return `<span class="badge badge-err">${esc(s)}</span>`;
  if (s === "In Progress" || s === "Pending Retry") return `<span class="badge badge-warn">${esc(s)}</span>`;
  return `<span class="badge badge-black">${esc(s)}</span>`;
}
