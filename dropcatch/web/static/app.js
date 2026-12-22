/* DropCatch console. Plain JS, no build step. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ACCENTS = ["#ff705e", "#ffaf45", "#52dc94", "#79a5ff", "#ba94ff"];
const PAGES = {
  drops: "Daily drops", closeouts: "Expired closeouts", geo: "City + service", words: "Dictionary words", race: "Manual race", schedule: "Scheduled windows", watch: "Auto-register",
  score: "Domain scoring", rules: "Scoring rules",
  prices: "Price alerts", check: "Availability checker", accounts: "Registrar accounts", settings: "Settings",
};

const S = {
  page: "race", timer: null, registrars: [], accounts: [], summary: {},
  race: { tab: "all", pool: null, runId: Number(localStorage.dcRun) || null, filter: "", domains: localStorage.dcDomains || "" },
  schedFilter: "", watchFilter: "", priceFilter: "",
  score: { rows: [], total: 0, min: Number(localStorage.dcScoreMin ?? 50), type: "", tld: "", q: "", sel: new Set() }, rulesCat: "",
  drops: { view: "free", min: 0, q: "", tld: "" },
  co: { src: "godaddy", min: 0, q: "", tld: "", maxp: 0, mintld: 0, sort: "score" },
  geo: { view: "find", min: 0, mingeo: 0, q: "", cat: "", kind: "", cc: "", st: "", sort: "geo", weak: false, free: false,
    pq: "", pkind: "", pcc: "", pmin: 0, pshow: "", poff: 0, sq: "", scat: "" },
  wd: { view: "find", min: 0, minwv: 0, q: "", st: "", sort: "wv", lang: "", wk: "", infl: false, pall: false, pst: "" },
};

// ---------------------------------------------------------------- helpers
async function api(path, opts = {}) {
  const quiet = opts.quiet || path === "/api/summary";
  if (!quiet) busy(1);
  let r;
  try {
    r = await fetch(path, {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json", "X-Requested-With": "dropcatch" },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } finally { if (!quiet) busy(-1); }
  if (r.status === 401 && !path.startsWith("/api/auth")) { showLogin(); throw new Error("login required"); }
  const data = r.headers.get("content-type")?.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(data.detail || data || r.statusText);
  return data;
}
function toast(msg, ms = 3500) {
  const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden"); t.classList.add("show");
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove("show"), ms);
}
// Every action: the button pressed shows a spinner until the work is done.
const run = (fn) => async (...a) => {
  const b = a[0] instanceof Event ? a[0].currentTarget : null;
  const btn = b instanceof Element && b.matches(".btn") ? b : null;
  btn?.classList.add("busy");
  try { await fn(...a); } catch (e) { toast(e.message); } finally { btn?.classList.remove("busy"); }
};
const st = (s) => `<span class="st ${esc(s)}">${esc(String(s ?? "").replace("_", " "))}</span>`;
const time = (iso) => iso ? iso.slice(11, 23).replace(/\.?0+$/, "") : "-";
const dt = (iso) => iso ? iso.slice(0, 16).replace("T", " ") : "-";
function ago(iso) {
  if (!iso) return "-";
  const s = (Date.now() - Date.parse(iso)) / 1000, a = Math.abs(s);
  const t = a < 60 ? `${a | 0}s` : a < 3600 ? `${(a / 60) | 0}m` : a < 172800 ? `${(a / 3600) | 0}h` : `${(a / 86400) | 0}d`;
  return s >= 0 ? `${t} ago` : `in ${t}`;
}
function lines(text) {
  return [...new Set(text.split(/[\s,]+/).map((d) => d.trim().toLowerCase()).filter((d) => d.includes(".")))];
}
function regLabel(key) { return S.registrars.find((r) => r.key === key)?.label || key; }
function regOptions(sel) {
  const accts = S.accounts.filter((a) => a.enabled);
  const list = accts.length ? accts : [{ registrar: "dryrun", label: "Dry run (simulated)" }];
  return list.map((a) => `<option value="${a.registrar}" ${a.registrar === sel ? "selected" : ""}>${esc(a.label)}</option>`).join("");
}
function spark(vals, w = 90, h = 24) {
  if (!vals || vals.length < 2) return "";
  const mn = Math.min(...vals), mx = Math.max(...vals), r = mx - mn || 1;
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * w},${h - 2 - ((v - mn) / r) * (h - 4)}`).join(" ");
  const col = vals.at(-1) >= vals[0] ? "var(--ok)" : "var(--bad)";
  return `<svg class="spark" width="${w}" height="${h}"><polyline fill="none" stroke="${col}" stroke-width="1.5" points="${pts}"/></svg>`;
}
function viewSwitch(cur, attr) {
  return `<span class="seg">${[["cards", "Cards"], ["table", "Table"]].map(([k, l]) => `<button class="${cur === k ? "on" : ""}" data-${attr}="${k}">${l}</button>`).join("")}</span>`;
}
function couponHint() {
  const names = S.registrars.filter((r) => r.supports_coupon).map((r) => r.label);
  return `Optional. Overrides the account's default coupon. Used by ${names.join(", ")}; other registrars ignore it.`;
}
function couponPill(code) { return code ? ` <span class="pill" title="coupon">🏷 ${esc(code)}</span>` : ""; }
function bar(pct) { return `<div class="bar"><i style="width:${Math.max(0, Math.min(100, pct)).toFixed(1)}%"></i></div>`; }
function toggle(id, on) { return `<button class="toggle ${on ? "on" : ""}" id="${id}" aria-pressed="${on}"></button>`; }
function filters(names, cur, attr) {
  return `<div class="tabs">${["", ...names].map((n) => `<span class="tab ${n === cur ? "on" : ""}" data-${attr}="${n}">${n ? n.replace("_", " ") : "all"}</span>`).join("")}</div>`;
}
function stats(pairs) {
  return `<div class="stats">${pairs.map(([k, v, c = ""]) => `<div class="stat ${c}"><div class="k">${k}</div><div class="v">${typeof v === "number" ? v.toLocaleString() : (v ?? 0)}</div></div>`).join("")}</div>`;
}

// ---------------------------------------------------------------- smooth updates
// Containers that refresh (stats, tables, live logs) are patched in place with
// morphdom instead of replaced: scroll position, focus, the caret and anything
// half-typed survive a refresh, and only the cells that changed are touched.
const HANDLER_PROPS = ["onclick", "onchange", "oninput", "onsubmit", "onkeydown", "ondblclick"];
const EDITABLE = /^(INPUT|TEXTAREA|SELECT)$/;
function patch(el, html) {
  if (!el) return;
  if (typeof morphdom !== "function") { el.innerHTML = html; return; }
  const next = el.cloneNode(false);
  next.innerHTML = html;
  const active = document.activeElement;
  morphdom(el, next, {
    childrenOnly: true,
    onBeforeElUpdated(from, to) {
      // Handlers are re-bound by the page code after each render; drop the old ones
      // so a reused node never keeps a handler that belonged to something else.
      for (const h of HANDLER_PROPS) if (from[h]) from[h] = null;
      if (from === active && EDITABLE.test(from.tagName)) return false; // keep what the user is typing
      return !from.isEqualNode(to);
    },
  });
  watchMore(el);
  decorateSort(el);
}
Object.defineProperty(Element.prototype, "html", { set(v) { patch(this, v); }, configurable: true });

// Filters react while you type (no Enter needed). Only filter boxes are listed:
// fields that save settings keep saving on change/blur as before.
const LIVE_FILTERS = new Set(["sc-q", "dr-q", "dr-min", "dr-mintld", "co-q", "co-min", "co-maxp", "co-mintld",
  "gf-q", "gf-geo", "gf-min", "gp-q", "gl-q", "gl-min", "gs-q", "wd-q", "wd-wv", "wd-min", "wp-q"]);
document.addEventListener("input", (e) => {
  const el = e.target;
  if (!LIVE_FILTERS.has(el.id)) return;
  clearTimeout(el._live);
  el._live = setTimeout(() => { if (el.isConnected && el.value !== el._sent) { el._sent = el.value; el.dispatchEvent(new Event("change")); } }, 160);
});
document.addEventListener("change", (e) => {
  // The blur after live filtering fires a native change with the same value: skip that repeat.
  const el = e.target;
  if (LIVE_FILTERS.has(el.id) && e.isTrusted) {
    if (el.value === el._sent) e.stopImmediatePropagation();
    else el._sent = el.value;
  }
}, true);

// Long tables draw their first rows at once and the rest as you scroll, so a
// page with thousands of names opens and filters without a pause.
const LIM = {}, MORE = {}, CACHE = {};
function lim(key, sig, cap, redraw, step = 250) {
  const s = LIM[key];
  if (!s || s.sig !== sig) LIM[key] = { sig, n: step };
  MORE[key] = redraw;
  saveFilters();
  return Math.min(LIM[key].n, cap);
}
function moreRow(key, total, cap, cols) {
  const n = Math.min(LIM[key]?.n ?? 0, cap);
  return total > n && n < cap ? `<tr class="more-row"><td colspan="${cols}" data-more="${key}"><span class="spin"></span> Loading more… ${n.toLocaleString()} of ${Math.min(total, cap).toLocaleString()}</td></tr>` : "";
}
function watchMore(root) {
  for (const td of root.querySelectorAll("[data-more]")) {
    if (td._io) continue;
    const io = (td._io = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect(); td._io = null;
      const k = td.dataset.more;
      if (LIM[k]) LIM[k].n += 500;
      requestAnimationFrame(() => MORE[k]?.());
    }, { root: td.closest(".table-wrap"), rootMargin: "600px" }));
    io.observe(td);
  }
}

// Click a column header to sort by it (again to flip, a third time to go back
// to the list's own order). Sorting works on the data, so it covers every row,
// not just the ones drawn so far, and is remembered between visits.
const CSORT = (() => { try { return JSON.parse(localStorage.dcSort || "{}"); } catch { return {}; } })();
const num = (v) => { const n = typeof v === "number" ? v : parseFloat(String(v ?? "").replace(/[^0-9.\-]/g, "")); return isNaN(n) ? null : n; };
const COLS = {
  // header text (lower case) -> [value, first-click direction: -1 high first, 1 low first]
  drops: { domain: [(r) => r.domain, 1], score: [(r) => r.score, -1], tlds: [(r) => r.tlds ?? null, -1], type: [(r) => r.type, 1],
    registry: [(r) => r.status, 1], drops: [(r) => r.drop || null, 1], list: [(r) => r.source, 1], verdict: [(r) => r.verdict, 1] },
  co: { domain: [(r) => r.domain, 1], score: [(r) => r.score, -1], price: [(r) => num(r.price), 1], tlds: [(r) => r.tlds ?? null, -1],
    "godaddy value": [(r) => num(r.value), -1], "estibot value": [(r) => num(r.value), -1], age: [(r) => num(r.age), -1], ends: [(r) => r.ends || null, 1], type: [(r) => r.type, 1], verdict: [(r) => r.verdict, 1] },
  geo: { domain: [(r) => r.domain, 1], geo: [(r) => r.geo ?? null, -1], score: [(r) => r.score, -1], place: [(r) => r.pop ?? null, -1], service: [(r) => r.service, 1],
    where: [(r) => r.kind, 1], status: [(r) => r.status, 1], "drop / ends": [(r) => r.drop || r.ends || null, 1], tlds: [(r) => r.tlds ?? null, -1] },
  gpaste: { domain: [(r) => r.domain, 1], geo: [(r) => r.geo ?? null, -1], score: [(r) => r.score, -1], place: [(r) => r.pop ?? null, -1], service: [(r) => r.service, 1], status: [(r) => r.status, 1] },
  words: { domain: [(r) => r.domain, 1], "word value": [(r) => r.wv ?? null, -1], score: [(r) => r.score, -1], word: [(r) => r.word, 1],
    where: [(r) => r.kind, 1], status: [(r) => r.status, 1], "drop / ends": [(r) => r.drop || r.ends || null, 1], tlds: [(r) => r.tlds ?? null, -1] },
  wpaste: { domain: [(r) => r.domain, 1], "word value": [(r) => r.wv ?? null, -1], score: [(r) => r.score, -1], word: [(r) => r.word || null, 1], status: [(r) => r.status, 1] },
  score: { domain: [(r) => r.domain, 1], score: [(r) => r.score, -1], type: [(r) => r.type, 1], words: [(r) => (Array.isArray(r.words) ? r.words.length : String(r.words || "").split(" ").length), 1],
    tlds: [(r) => r.tlds ?? null, -1], "godaddy auction": [(r) => r.bids ?? null, -1], verdict: [(r) => r.verdict, 1] },
};
function colSort(key, rows) {
  const s = CSORT[key], c = s && COLS[key]?.[s.col];
  if (!c) return rows;
  const f = c[0], d = s.dir;
  return rows.map((r) => [f(r), r]).sort(([x], [y]) => {
    const ex = x === null || x === undefined || x === "", ey = y === null || y === undefined || y === "";
    if (ex || ey) return ex - ey; // blanks last either way
    return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y))) * d;
  }).map(([, r]) => r);
}
function decorateSort(root) {
  for (const t of root.querySelectorAll("table[data-sk]")) {
    const key = t.dataset.sk, s = CSORT[key];
    for (const th of t.querySelectorAll("thead th")) {
      const col = th.textContent.trim().toLowerCase();
      if (!COLS[key]?.[col]) continue;
      th.dataset.col = col; th.classList.add("sortable");
      th.classList.toggle("asc", s?.col === col && s.dir === 1); th.classList.toggle("desc", s?.col === col && s.dir === -1);
    }
  }
}
document.addEventListener("click", (e) => {
  const th = e.target.closest("th.sortable"); if (!th) return;
  const key = th.closest("table").dataset.sk, col = th.dataset.col, first = COLS[key][col][1], s = CSORT[key];
  if (!s || s.col !== col) CSORT[key] = { col, dir: first };
  else if (s.dir === first) s.dir = -first;
  else delete CSORT[key];
  localStorage.dcSort = JSON.stringify(CSORT);
  MORE[key]?.();
});

// Filters, tabs and views are remembered between visits and app restarts.
const KEEP = { drops: ["view", "min", "q", "tld", "mintld"], co: ["src", "min", "q", "tld", "maxp", "mintld", "sort"],
  geo: ["view", "min", "mingeo", "q", "cat", "kind", "cc", "st", "sort", "weak", "pall", "pst"],
  wd: ["view", "min", "minwv", "q", "st", "sort", "lang", "wk", "infl", "pall", "pst"] };
function restoreFilters() {
  try {
    const saved = JSON.parse(localStorage.dcFilters || "{}");
    for (const [k, fields] of Object.entries(KEEP)) for (const f of fields) if (saved[k] && f in saved[k]) S[k][f] = saved[k][f];
  } catch { /* first run */ }
}
function saveFilters() {
  const out = {};
  for (const [k, fields] of Object.entries(KEEP)) { out[k] = {}; for (const f of fields) out[k][f] = S[k][f]; }
  localStorage.dcFilters = JSON.stringify(out);
}

// A thin progress line at the top while the app waits on the server.
let PENDING = 0, BUSY_T = 0;
function busy(d) {
  PENDING = Math.max(0, PENDING + d);
  clearTimeout(BUSY_T);
  if (PENDING) BUSY_T = setTimeout(() => $("#busybar")?.classList.add("on"), 250);
  else $("#busybar")?.classList.remove("on");
}

// ---------------------------------------------------------------- theme
// Keep marketplace navigation separate so dragging a name always selects text.
function domainName(name, link) {
  const open = link ? ` <a class="market-link" href="${esc(link)}" target="_blank" rel="noopener" aria-label="Open listing for ${esc(name)}" title="Open listing">↗</a>` : "";
  return `<span class="domain-name" title="Highlight and use Copy for the full domain">${esc(name)}</span>${open}`;
}

function selectedDomain(node, offset, end) {
  if (node.nodeType === Node.TEXT_NODE) return node.parentElement.closest(".domain-name");
  return node.closest(".domain-name") || node.childNodes[offset - Number(end)]?.closest?.(".domain-name");
}

// Only narrow a copy when both ends of the highlight are domain names.
document.addEventListener("copy", (event) => {
  const selection = window.getSelection();
  if (!event.clipboardData || !selection?.rangeCount || selection.isCollapsed ||
      event.target.closest?.("input, textarea, [contenteditable]")) return;
  const range = selection.getRangeAt(0);
  const first = selectedDomain(range.startContainer, range.startOffset, false);
  const last = selectedDomain(range.endContainer, range.endOffset, true);
  if (!first || !last) return;
  const names = first === last ? [first] :
    [...range.commonAncestorContainer.querySelectorAll(".domain-name")].filter(el => range.intersectsNode(el));
  event.clipboardData.setData("text/plain", names.map(el => el.textContent).join("\n"));
  event.preventDefault();
});

function applyTheme() {
  document.documentElement.dataset.theme = localStorage.dcTheme || "dark";
  const accent = localStorage.dcAccent || ACCENTS[0];
  document.documentElement.style.setProperty("--accent", accent);
  document.documentElement.style.setProperty("--ink", ACCENTS.includes(accent) ? "#111317" : "#fff");
  $("#theme-btn").textContent = (localStorage.dcTheme || "dark") === "dark" ? "Light" : "Dark";
  const palette = ACCENTS.includes(accent) ? ACCENTS : [...ACCENTS, accent];
  $("#accents").innerHTML = palette.map((c) => `<button style="background:${esc(c)}" class="${c === accent ? "on" : ""}" data-c="${esc(c)}" aria-label="Accent ${esc(c)}" aria-pressed="${c === accent}" title="${esc(c)}"></button>`).join("");
}
$("#theme-btn").onclick = () => { localStorage.dcTheme = (localStorage.dcTheme || "dark") === "dark" ? "light" : "dark"; applyTheme(); };
$("#accents").onclick = (e) => { if (e.target.dataset.c) { localStorage.dcAccent = e.target.dataset.c; applyTheme(); } };

// ---------------------------------------------------------------- auth
async function boot() {
  applyTheme();
  const s = await api("/api/auth/state");
  if (!s.user) return showLogin(s.setup_needed);
  $("#login").classList.add("hidden");
  $("#shell").classList.remove("hidden");
  await loadMeta();
  restoreFilters();
  go(location.pathname.slice(1) || "drops", false);
  tickClock();
  setInterval(tickClock, 1000);
  setInterval(run(refreshSummary), 2000);
  refreshSummary();
  setTimeout(prefetch, 1200);
}
// Load the big lists in the background after sign-in, so the first visit to
// each page is already instant.
async function prefetch() {
  for (const [k, path] of [["drops", "/api/drops?rows=true"], ["closeouts", "/api/closeouts?rows=true"], ["geo", "/api/geo?rows=true"], ["words", "/api/words?rows=true"]]) {
    if (CACHE[k] || S.page === k) continue;
    try { CACHE[k] = await api(path, { quiet: true }); } catch { /* the page loads it on its own */ }
  }
}
function showLogin(setup = false) {
  $("#shell").classList.add("hidden");
  $("#login").classList.remove("hidden");
  $("#login-form").dataset.setup = setup ? "1" : "";
  $("#login-hint").textContent = setup ? "First run: create the admin account (password: 8+ characters)." : "Sign in to your console.";
  $("#login-btn").textContent = setup ? "Create admin & sign in" : "Sign in";
}
$("#login-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = new FormData(e.target), body = { username: f.get("username"), password: f.get("password") };
  try {
    await api(e.target.dataset.setup ? "/api/auth/setup" : "/api/auth/login", { method: "POST", body });
    $("#login-err").textContent = ""; boot();
  } catch (err) { $("#login-err").textContent = err.message; }
};
$("#logout-btn").onclick = run(async () => { await api("/api/auth/logout", { method: "POST" }); showLogin(); });

async function loadMeta() {
  [S.registrars, S.accounts] = await Promise.all([api("/api/registrars"), api("/api/accounts")]);
}
function tickClock() { $("#utc").textContent = new Date().toISOString().slice(11, 19); }
async function refreshSummary() {
  const s = (S.summary = await api("/api/summary"));
  $("#active-runs").textContent = s.active_runs;
  const watch = $("#sw-watch");
  if (watch && !watch.disabled) {
    watch.classList.toggle("on", !!s.switches.watch_enabled);
    watch.setAttribute("aria-pressed", String(!!s.switches.watch_enabled));
  }
  $("#b-race").classList.toggle("hidden", !s.races_running);
  $("#b-sched").textContent = (s.schedules.running + s.schedules.armed + s.schedules.queued) || "";
  $("#b-watch").textContent = (s.watches.available + s.watches.registering) || "";
  $("#b-alerts").textContent = s.alerts_24h || "";
  $("#b-accts").textContent = s.accounts || "";
}

// ---------------------------------------------------------------- router
const SCROLL = {};
function go(page, push = true) {
  if (!PAGES[page]) page = "drops";
  if (S.page) SCROLL[S.page] = window.scrollY;
  S.page = page;
  if (push && location.pathname !== "/" + page) history.pushState(null, "", "/" + page);
  else history.replaceState(null, "", "/" + page);
  $$("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.page === page));
  $("#page-title").textContent = PAGES[page];
  clearInterval(S.timer);
  document.body.classList.remove("menu-open");
  const p = PAGE[page], el = $("#page");
  if (p.poll) S.timer = setInterval(run(p.poll), p.every || 1000);
  const shown = run(p.render)();
  el.classList.remove("enter"); void el.offsetWidth; el.classList.add("enter"); // fade the new page in
  shown.then(() => requestAnimationFrame(() => window.scrollTo(0, SCROLL[page] || 0))); // back where you were
  return shown;
}
window.addEventListener("popstate", () => go(location.pathname.slice(1) || "drops", false)); // browser Back/Forward
// Polling keeps running while the window is hidden or minimised. Browsers may slow timers in a hidden window,
// so the page also refreshes at once when you come back.
document.addEventListener("visibilitychange", () => {
  if (document.hidden || $("#shell").classList.contains("hidden")) return;
  const p = PAGE[S.page];
  run(p.poll || p.load || (async () => {}))();
  run(refreshSummary)();
});
// Keys: "/" jumps to the page's filter box, Esc leaves it or closes the menu.
document.addEventListener("keydown", (e) => {
  const typing = EDITABLE.test(document.activeElement?.tagName || "");
  if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const box = $$("#page input").find((i) => LIVE_FILTERS.has(i.id) && /q$/.test(i.id) && i.offsetParent);
    if (box) { e.preventDefault(); box.focus(); box.select(); }
  } else if (e.key === "Escape") {
    document.body.classList.remove("menu-open");
    if (typing && LIVE_FILTERS.has(document.activeElement.id)) document.activeElement.blur();
  }
});
$("#toast").onclick = () => $("#toast").classList.remove("show");
$("#menu-btn").onclick = () => document.body.classList.toggle("menu-open");
$("#scrim").onclick = () => document.body.classList.remove("menu-open");
document.addEventListener("keydown", (e) => { if (e.key === "Escape") [...document.querySelectorAll(".modal")].pop()?.remove(); });
$("#nav").onclick = (e) => { const a = e.target.closest("a[data-page]"); if (a && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey) { e.preventDefault(); go(a.dataset.page); } };

const PAGE = {};

// ---------------------------------------------------------------- manual race
PAGE.race = {
  async render() {
    await loadMeta();
    const accts = S.accounts.filter((a) => a.enabled);
    const pool = accts.length ? accts : [{ registrar: "dryrun", label: "Dry run (simulated)", protocol: "simulation", rate_note: "" }];
    if (!S.race.pool) S.race.pool = new Set(pool.map((a) => a.registrar));
    const tab = S.race.tab;
    const cur = pool.find((a) => a.registrar === tab);
    if (S.page !== "race") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      ${accts.length ? "" : `<div class="card muted">No registrar accounts yet, so races use the <b>dry-run</b> simulator. Add real accounts under <a data-go="accounts">Registrar accounts</a>.</div>`}
      <div class="card">
        <div class="tabs" id="race-tabs">
          <span class="tab ${tab === "all" ? "on" : ""}" data-tab="all">All registrars <span class="proto">race · ${S.race.pool.size}</span></span>
          ${pool.map((a) => `<span class="tab ${tab === a.registrar ? "on" : ""}" data-tab="${a.registrar}">${esc(a.label)} <span class="proto">${esc(a.protocol || "")}</span></span>`).join("")}
        </div>
        ${cur?.rate_note ? `<p class="muted">Rate limit: ${esc(cur.rate_note)}</p>` : ""}
        <div class="grid g2">
          <div>
            <label>Target domains <span id="dcount"></span><textarea id="r-domains" rows="7" placeholder="one per line">${esc(S.race.domains)}</textarea></label>
            <div class="row gap" style="margin-top:8px">
              <button class="btn sm" id="r-fromwatch">Paste from watchlist</button>
              <button class="btn sm" id="r-dedupe">Dedupe &amp; sort</button>
              <button class="btn sm ghost" id="r-clearlist">Clear list</button>
            </div>
          </div>
          <div class="stack">
            <div class="form">
              <label>Request interval (ms)<input id="r-interval" type="number" min="20" value="${localStorage.dcInterval || 500}"></label>
              <label>Stop after (seconds)<input id="r-max" type="number" min="5" value="${localStorage.dcMax || 600}"></label>
              <label title="${esc(couponHint())}">Coupon code<input id="r-coupon" placeholder="optional" value="${esc(localStorage.dcCoupon || "")}"></label>
            </div>
            <div class="muted" id="rps"></div>
            ${tab === "all" ? `<div><div class="muted" style="margin-bottom:6px">Race pool (click to leave one out)</div><div class="row gap" id="r-pool">
              ${pool.map((a) => `<span class="chip ${S.race.pool.has(a.registrar) ? "" : "off"}" data-k="${a.registrar}">${esc(a.label)}</span>`).join("")}</div></div>` : ""}
            <div class="row gap">
              <button class="btn primary" id="r-start">Start</button>
              <button class="btn danger" id="r-stop">Stop</button>
              <button class="btn ghost" id="r-clear">Clear results</button>
            </div>
          </div>
        </div>
      </div>
      <div class="card" id="r-live"></div>
    </div>`;
    const ta = $("#r-domains");
    const upd = () => {
      S.race.domains = localStorage.dcDomains = ta.value;
      const n = lines(ta.value).length, iv = Math.max(20, +$("#r-interval").value || 500);
      const regs = tab === "all" ? S.race.pool.size : 1;
      $("#dcount").textContent = `· ${n} unique`;
      $("#rps").textContent = `≈ ${((1000 / iv) * n * regs).toFixed(1)} requests/second across ${regs} registrar${regs === 1 ? "" : "s"}`;
      localStorage.dcInterval = $("#r-interval").value; localStorage.dcMax = $("#r-max").value; localStorage.dcCoupon = $("#r-coupon").value.trim();
    };
    ta.oninput = $("#r-interval").oninput = $("#r-max").oninput = $("#r-coupon").oninput = upd; upd();
    $("#race-tabs").onclick = (e) => { const t = e.target.closest("[data-tab]"); if (t) { S.race.tab = t.dataset.tab; PAGE.race.render(); } };
    $("#r-pool")?.addEventListener("click", (e) => {
      const c = e.target.closest("[data-k]"); if (!c) return;
      S.race.pool.has(c.dataset.k) ? S.race.pool.delete(c.dataset.k) : S.race.pool.add(c.dataset.k);
      c.classList.toggle("off"); upd();
    });
    $("#r-dedupe").onclick = () => { ta.value = lines(ta.value).sort().join("\n"); upd(); };
    $("#r-clearlist").onclick = () => { ta.value = ""; upd(); };
    $("#r-fromwatch").onclick = run(async () => {
      const w = await api("/api/watches");
      ta.value = lines(ta.value + "\n" + w.filter((x) => !["secured", "lost", "needs_attention"].includes(x.status)).map((x) => x.domain).join("\n")).join("\n"); upd();
    });
    $("#r-start").onclick = run(async () => {
      const regs = tab === "all" ? [...S.race.pool] : [tab];
      const r = await api("/api/races", { method: "POST", body: { domains: lines(ta.value), registrars: regs, interval_ms: +$("#r-interval").value, max_seconds: +$("#r-max").value, coupon: $("#r-coupon").value.trim() } });
      S.race.runId = r.id; localStorage.dcRun = r.id; toast(`Race #${r.id} started`); PAGE.race.poll();
    });
    $("#r-stop").onclick = run(async () => { if (S.race.runId) await api(`/api/races/${S.race.runId}/stop`, { method: "POST" }); });
    $("#r-clear").onclick = () => { S.race.runId = null; localStorage.removeItem("dcRun"); PAGE.race.poll(); };
    $("[data-go]")?.addEventListener("click", () => go("accounts"));
    PAGE.race.poll();
  },
  async poll() {
    const box = $("#r-live"); if (!box) return;
    if (!S.race.runId) { box.html = `<p class="muted">No run selected. Start a race to see every response here.</p>`; return; }
    const order = localStorage.dcOrder || "newest";
    const r = await api(`/api/races/${S.race.runId}?limit=300&order=${order}${S.race.filter ? "&status=" + S.race.filter : ""}`);
    const s = r.stats, secs = ((r.ended_at ? Date.parse(r.ended_at) : Date.now()) - Date.parse(r.started_at)) / 1000;
    box.html = `
      <div class="row between" style="margin-bottom:10px"><h3>Run #${r.id} ${st(r.status)}${couponPill(r.coupon)}</h3>
        <a class="btn sm" href="/api/attempts/race/${r.id}.csv">Export CSV</a></div>
      ${stats([["Requests sent", s.sent], ["Catches", s.catches, "ok"], ["Taken", s.taken], ["Rate limited", s.rate_limited, "warn"], ["Errors", s.errors + s.timeouts, "bad"], ["Elapsed", new Date(secs * 1000).toISOString().slice(11, 19)]])}
      <div class="row between" style="margin-top:12px">${filters(["caught", "taken", "rate_limited", "error", "timeout"], S.race.filter, "f")}
        <span class="seg">${[["newest", "Newest first"], ["oldest", "Oldest first"]].map(([k, l]) => `<button class="${order === k ? "on" : ""}" data-ord="${k}">${l}</button>`).join("")}</span></div>
      <div class="table-wrap"><table><thead><tr><th>#</th><th>Time</th><th>Domain</th><th>Registrar</th><th>Status</th><th>Error code</th><th>Response</th><th>Message</th></tr></thead><tbody>
      ${r.results.map((x) => `<tr><td class="mono">${x.n}</td><td class="mono">${time(x.at)}</td><td>${domainName(x.domain)}</td><td>${esc(regLabel(x.registrar))}</td><td>${st(x.status)}</td><td class="mono">${esc(x.error_code)}</td><td class="mono">${x.http_status ?? ""}</td><td class="muted">${esc(x.message)}</td></tr>`).join("") || `<tr><td colspan="8" class="muted">Waiting for responses…</td></tr>`}
      </tbody></table></div>`;
    $$("[data-f]", box).forEach((t) => (t.onclick = () => { S.race.filter = t.dataset.f; PAGE.race.poll(); }));
    $$("[data-ord]", box).forEach((t) => (t.onclick = () => { localStorage.dcOrder = t.dataset.ord; PAGE.race.poll(); }));
  },
};

// ---------------------------------------------------------------- scheduled windows
PAGE.schedule = {
  async render() {
    await loadMeta();
    const today = new Date().toISOString().slice(0, 10);
    if (S.page !== "schedule") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="switch"><div><b>Scheduled windows service</b><div class="muted">Master switch: scheduled windows hold fire while this is off. Windows run server-side, with this screen closed.</div></div>${toggle("sw-sched", S.summary.switches?.schedule_enabled)}</div>
      <div id="s-stats"></div>
      <div class="card"><h3>Add a drop window (all times UTC)</h3>
        <div class="form">
          <label>Domain<input id="s-domain" placeholder="example.com"></label>
          <label>Drop date (UTC)<input id="s-date" type="date" value="${today}"></label>
          <label>Start time (UTC)<input id="s-start" type="time" step="1" value="18:55:00"></label>
          <label>End time (UTC)<input id="s-end" type="time" step="1" value="19:30:00"></label>
          <label>Interval (ms)<input id="s-interval" type="number" min="20" value="500"></label>
          <label>Registrar<select id="s-reg">${regOptions()}</select></label>
          <label title="${esc(couponHint())}">Coupon code<input id="s-coupon" placeholder="optional"></label>
          <button class="btn primary" id="s-add">Add window</button>
        </div>
      </div>
      <div id="s-live"></div>
      <div class="card"><div class="row between"><div id="s-filters"></div><div id="s-view"></div></div><div id="s-table"></div></div>
      <div class="card hidden" id="s-log"></div>
    </div>`;
    $("#sw-sched").onclick = run(async (e) => {
      const on = !e.target.classList.contains("on");
      await api("/api/settings", { method: "PUT", body: { schedule_enabled: on } }); e.target.classList.toggle("on", on); refreshSummary();
    });
    $("#s-add").onclick = run(async () => {
      await api("/api/schedules", { method: "POST", body: { domain: $("#s-domain").value, date: $("#s-date").value, start: $("#s-start").value, end: $("#s-end").value, interval_ms: +$("#s-interval").value, registrar: $("#s-reg").value, coupon: $("#s-coupon").value.trim() } });
      $("#s-domain").value = ""; toast("Window scheduled"); PAGE.schedule.poll();
    });
    PAGE.schedule.poll();
  },
  async poll() {
    if (!$("#s-table")) return;
    const rows = await api("/api/schedules");
    const count = (s) => rows.filter((r) => r.status === s).length;
    const next = rows.filter((r) => ["queued", "armed"].includes(r.status)).sort((a, b) => a.start_at.localeCompare(b.start_at))[0];
    $("#s-stats").html = stats([["Processing", count("running")], ["Scheduled", count("queued") + count("armed")], ["Caught", count("caught"), "ok"], ["Missed", count("missed"), "bad"], ["Next window", next ? ago(next.start_at).replace("in ", "") : "-"]]);
    const hms = (sec) => new Date(Math.max(sec, 0) * 1000).toISOString().slice(11, 19);
    const card = (r) => {
      const began = Math.max(Date.parse(r.start_at), Date.parse(r.created_at)), end = Date.parse(r.end_at);
      const running = r.status === "running";
      const el = running ? (Date.now() - began) / 1000 : 0, left = (end - Date.now()) / 1000;
      const pct = running ? ((Date.now() - began) / Math.max(end - began, 1)) * 100 : ["caught", "missed"].includes(r.status) ? 100 : 0;
      return `<div class="card live-card"><div class="row between"><b>${domainName(r.domain)}${couponPill(r.coupon)}</b>${st(r.status)}</div>
        <div class="muted">${esc(regLabel(r.registrar))} · ${r.start_at.slice(0, 10)} · ${time(r.start_at).slice(0, 8)} → ${time(r.end_at).slice(0, 8)} UTC · ${r.interval_ms} ms</div>
        ${bar(pct)}
        <div class="mini"><span>Attempts</span><span>Rate</span><span>${running ? "Elapsed" : "Starts"}</span><span>Left</span>
        <b>${r.attempts}</b><b>${running ? (r.attempts / Math.max(el, 1)).toFixed(1) + "/s" : "-"}</b><b>${running ? hms(el) : ["queued", "armed", "paused"].includes(r.status) ? ago(r.start_at) : "-"}</b><b>${running || ["queued", "armed"].includes(r.status) ? hms(left) : "-"}</b></div>
        <div class="muted mono" style="margin-top:6px">last: ${esc(r.last_response || "-")}</div>
        <div class="row gap" style="margin-top:8px">${actions(r)}</div></div>`;
    };
    const actions = (r) => `${["caught", "missed"].includes(r.status) ? "" : `<button class="btn sm" data-p="${r.id}" data-on="${r.status === "paused" ? 0 : 1}">${r.status === "paused" ? "Resume" : "Pause"}</button>`}
        <button class="btn sm" data-log="${r.id}">Log</button><button class="btn sm danger" data-d="${r.id}">×</button>`;
    const live = rows.filter((r) => r.status === "running");
    const view = localStorage.dcSchedView || "table";
    $("#s-live").html = live.length && view === "table" ? `<div class="grid g2">${live.map(card).join("")}</div>` : "";
    $("#s-filters").html = filters(["running", "paused", "armed", "queued", "caught", "missed"], S.schedFilter, "sf");
    $("#s-view").html = viewSwitch(view, "sv");
    $$("[data-sf]").forEach((t) => (t.onclick = () => { S.schedFilter = t.dataset.sf; PAGE.schedule.poll(); }));
    $$("[data-sv]").forEach((t) => (t.onclick = () => { localStorage.dcSchedView = t.dataset.sv; PAGE.schedule.poll(); }));
    const shown = rows.filter((r) => !S.schedFilter || r.status === S.schedFilter);
    if (view === "cards") $("#s-table").html = shown.length ? `<div class="grid g2" style="margin-top:10px">${shown.map(card).join("")}</div>` : `<p class="muted">No windows yet.</p>`;
    else $("#s-table").html = `<div class="table-wrap"><table><thead><tr><th>Domain</th><th>Status</th><th>Drop date</th><th>Window (UTC)</th><th>Interval</th><th>Registrar</th><th>Attempts</th><th>Last response</th><th></th></tr></thead><tbody>
      ${shown.map((r) => `<tr><td><b>${domainName(r.domain)}</b>${r.source === "watch" ? ' <span class="pill">auto</span>' : ""}${couponPill(r.coupon)}</td><td>${st(r.status)}</td><td class="mono">${r.start_at.slice(0, 10)}</td>
      <td class="mono">${time(r.start_at).slice(0, 8)} – ${time(r.end_at).slice(0, 8)}</td><td class="mono">${r.interval_ms} ms</td><td>${esc(regLabel(r.registrar))}</td><td class="mono">${r.attempts}</td>
      <td class="mono muted">${esc(r.last_response || "")}</td>
      <td class="row gap">${actions(r)}</td></tr>`).join("") || `<tr><td colspan="9" class="muted">No windows yet.</td></tr>`}
      </tbody></table></div>`;
    $$("[data-p]").forEach((b) => (b.onclick = run(async () => { await api(`/api/schedules/${b.dataset.p}/pause`, { method: "POST", body: { paused: b.dataset.on === "1" } }); PAGE.schedule.poll(); })));
    $$("[data-d]").forEach((b) => (b.onclick = run(async () => { if (confirm("Delete this window?")) { await api(`/api/schedules/${b.dataset.d}`, { method: "DELETE" }); PAGE.schedule.poll(); } })));
    $$("[data-log]").forEach((b) => (b.onclick = run(async () => { S.schedLog = +b.dataset.log; S.schedLogFilter = ""; await PAGE.schedule.log(); $("#s-log").scrollIntoView({ behavior: "smooth" }); })));
    if (S.schedLog) await PAGE.schedule.log();
  },
  async log() {
    const box = $("#s-log"); if (!box || !S.schedLog) return;
    const f = S.schedLogFilter || "", order = localStorage.dcOrder || "newest";
    let a;
    try { a = await api(`/api/attempts/schedule/${S.schedLog}?limit=300&order=${order}${f ? "&status=" + f : ""}`); }
    catch { S.schedLog = null; box.classList.add("hidden"); return; }
    const s = a.stats;
    box.classList.remove("hidden");
    box.html = `<div class="row between"><h3>Request log · window #${S.schedLog}</h3><div class="row gap">
        <a class="btn sm" href="/api/attempts/schedule/${S.schedLog}.csv">Export CSV</a><button class="btn sm" id="s-log-close">Close</button></div></div>
      ${stats([["Requests sent", s.sent], ["Catches", s.catches, "ok"], ["Taken", s.taken], ["Rate limited", s.rate_limited, "warn"], ["Errors", s.errors + s.timeouts, "bad"]])}
      <div class="row between" style="margin-top:12px">${filters(["caught", "taken", "rate_limited", "error", "timeout"], f, "lf")}
        <span class="seg">${[["newest", "Newest first"], ["oldest", "Oldest first"]].map(([k, l]) => `<button class="${order === k ? "on" : ""}" data-lo="${k}">${l}</button>`).join("")}</span></div>
      <div class="table-wrap"><table><thead><tr><th>#</th><th>Time</th><th>Domain</th><th>Registrar</th><th>Status</th><th>Error code</th><th>Response</th><th>Message</th></tr></thead><tbody>
      ${a.results.map((x) => `<tr><td class="mono">${x.n}</td><td class="mono">${time(x.at)}</td><td>${domainName(x.domain)}</td><td>${esc(regLabel(x.registrar))}</td><td>${st(x.status)}</td><td class="mono">${esc(x.error_code)}</td><td class="mono">${x.http_status ?? ""}</td><td class="muted">${esc(x.message)}</td></tr>`).join("") || `<tr><td colspan="8" class="muted">No requests sent yet. They appear here once the window opens.</td></tr>`}
      </tbody></table></div>`;
    $("#s-log-close").onclick = () => { S.schedLog = null; box.classList.add("hidden"); };
    $$("[data-lf]", box).forEach((t) => (t.onclick = () => { S.schedLogFilter = t.dataset.lf; PAGE.schedule.log(); }));
    $$("[data-lo]", box).forEach((t) => (t.onclick = () => { localStorage.dcOrder = t.dataset.lo; PAGE.schedule.log(); }));
  },
};

// ---------------------------------------------------------------- auto-register
PAGE.watch = {
  every: 3000,
  async render() {
    await loadMeta();
    S.scoreGate = await api("/api/score/settings");
    if (S.page !== "watch") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="switch watch-service">
        <div><b>Auto-register service</b>
          <span class="muted">Free domains retry every 10 seconds in auto mode.</span>
          <details><summary>How retries work</summary>
            <p>Checks use RDAP, then WHOIS. A failed lookup never counts as available.
            Timeouts, rate limits and taken responses do not stop retries while the name remains free.
            Five consecutive account errors pause that domain. A domain is lost only when someone else registers it.</p>
          </details>
        </div>
        <div class="watch-power">${toggle("sw-watch", S.summary.switches?.watch_enabled)}</div>
      </div>
      <div id="w-stats"></div>
      <div id="w-paused" class="watch-notice"></div>
      <div class="card"><h3>Watch expiring domains</h3>
        <div class="grid g2">
          <label>Domains (one per line or comma separated)<textarea id="w-domains" placeholder="expired-brand.com&#10;retiredshop.net"></textarea></label>
          <div class="form">
            <label>Check every (min)<input id="w-every" type="number" min="1" value="15"></label>
            <label>Registrar<select id="w-reg">${regOptions()}</select></label>
            <label>Mode<select id="w-mode"><option value="auto">Auto-register</option><option value="notify">Notify only (email)</option></select></label>
            <label>Max price (optional)<input id="w-max" type="number" step="0.01" placeholder="no limit"></label>
            <label title="${esc(couponHint())}">Coupon code<input id="w-coupon" placeholder="optional"></label>
            <label title="Auto-register only names that score at least this (0-100). Empty uses the global setting under Scoring rules.">Min. score (optional)<input id="w-minscore" type="number" min="0" max="100" placeholder="${S.scoreGate?.gate ? `global ${S.scoreGate.min_score}` : "off"}"></label>
            <label class="inline"><input id="w-window" type="checkbox" checked> Also race a window at the predicted drop</label>
            <button class="btn primary" id="w-add">Watch</button>
          </div>
        </div>
      </div>
      <div id="w-avail"></div>
      <div class="card"><div class="row between"><div id="w-filters"></div><div id="w-view"></div></div><div id="w-table"></div></div>
    </div>`;
    $("#sw-watch").setAttribute("aria-label", "Auto-register service");
    $("#sw-watch").onclick = run(async (e) => {
      const on = !e.target.classList.contains("on");
      await api("/api/settings", { method: "PUT", body: { watch_enabled: on } });
      e.target.classList.toggle("on", on);
      e.target.setAttribute("aria-pressed", String(on));
      refreshSummary();
    });
    $("#w-add").onclick = run(async () => {
      const r = await api("/api/watches", { method: "POST", body: { domains: $("#w-domains").value, every_min: +$("#w-every").value, registrar: $("#w-reg").value, mode: $("#w-mode").value, auto_window: $("#w-window").checked, max_price: $("#w-max").value, coupon: $("#w-coupon").value.trim(), min_score: $("#w-minscore").value } });
      $("#w-domains").value = ""; toast(`Watching ${r.added} domain(s)` + (r.skipped?.length ? `; skipped ${r.skipped.length} line(s) that are not domain names: ${r.skipped.slice(0, 3).join(", ")}` : "")); PAGE.watch.poll();
    });
    if (S.prefillWatch) { $("#w-domains").value = S.prefillWatch; S.prefillWatch = ""; }
    PAGE.watch.poll();
  },
  async poll() {
    if (!$("#w-table")) return;
    const rows = await api("/api/watches");
    if (!$("#w-table")) return;
    const c = (...s) => rows.filter((r) => s.includes(r.status)).length;
    const nextCheck = rows.filter((r) => !["secured", "lost", "needs_attention"].includes(r.status) && r.next_check).map((r) => r.next_check).sort()[0];
    $("#w-stats").html = stats([["Watching", c("queued", "taken", "expired", "redemption", "pending_delete", "error")], ["Available now", c("available", "registering"), "ok"], ["Secured", c("secured"), "ok"], ["Lost", c("lost"), "bad"], ["Needs attention", c("needs_attention"), "warn"], ["Next check", nextCheck ? ago(nextCheck).replace("in ", "") : "-"]]);
    const paused = c("needs_attention");
    $("#w-paused").html = paused ? `
      <div><b>${paused} ${paused === 1 ? "domain paused" : "domains paused"}</b>
        <div>Check the registrar credentials and balance, then add each domain to the watch list again to resume.</div>
      </div>
      <button class="btn sm" id="w-review">Review domains</button>
      <a class="btn sm" href="/accounts" target="_blank" rel="noopener">Registrar accounts</a>` : "";
    if (paused) $("#w-review").onclick = async () => {
      S.watchFilter = "needs_attention";
      await PAGE.watch.poll();
      $("#w-filters")?.scrollIntoView({ block: "start" });
    };
    const view = localStorage.dcWatchView || "table";
    const regBtn = (r) => (r.status === "available" ? `<button class="btn primary sm" data-reg="${r.id}">Register now</button>` : "");
    const btns = (r) => `${regBtn(r)}<button class="btn sm" data-chk="${r.id}">Check</button><button class="btn sm danger" data-del="${r.id}">×</button>`;
    const card = (r) => `<div class="card live-card watch-card"><div class="row between"><b>${domainName(r.domain)}${couponPill(r.coupon)} ${scoreBadge(r.score, r.domain)}</b>${st(r.status)}</div>
      <div class="muted">${esc(regLabel(r.registrar))} · ${r.mode === "auto" ? "auto-register" : "notify only"} · every ${r.every_min} m${r.available_since ? ` · available ${ago(r.available_since)}` : ""}${r.rejections ? ` <span class="account-errors">${r.rejections}/5 account errors</span>` : ""}</div>
      <div class="mini"><span>Est. drop</span><span>Confidence</span><span>Checks</span><span>Next check</span>
        <b>${dt(r.estimated_drop)}</b><b>${esc(r.confidence || "-")}</b><b>${r.checks}</b><b>${["secured", "lost", "needs_attention"].includes(r.status) ? "—" : ago(r.next_check)}</b></div>
      <div class="muted">${esc(r.note || "")}</div>
      <div class="row gap" style="margin-top:8px">${btns(r)}</div></div>`;
    const av = rows.filter((r) => ["available", "registering"].includes(r.status));
    $("#w-avail").html = av.length && view === "table" && !S.watchFilter ? `<div class="grid g2">${av.map(card).join("")}</div>` : "";
    $("#w-filters").html = filters(["queued", "taken", "expired", "redemption", "pending_delete", "available", "registering", "secured", "lost", "needs_attention", "error"], S.watchFilter, "wf");
    $("#w-view").html = viewSwitch(view, "wv");
    $$("[data-wf]").forEach((t) => (t.onclick = () => { S.watchFilter = t.dataset.wf; PAGE.watch.poll(); }));
    $$("[data-wv]").forEach((t) => (t.onclick = () => { localStorage.dcWatchView = t.dataset.wv; PAGE.watch.poll(); }));
    const shown = rows.filter((r) => !S.watchFilter || r.status === S.watchFilter);
    if (view === "cards") $("#w-table").html = shown.length ? `<div class="grid g2" style="margin-top:10px">${shown.map(card).join("")}</div>` : `<p class="muted">Nothing watched yet.</p>`;
    else $("#w-table").html = `<div class="table-wrap"><table><thead><tr><th>Domain</th><th>Score</th><th>Status</th><th>Est. drop</th><th>Confidence</th><th>Checks</th><th>Every</th><th>Last checked</th><th>Next check</th><th>Registrar</th><th>Mode</th><th>Source</th><th></th></tr></thead><tbody>
      ${shown.map((r) => `<tr title="${esc(r.note || "")}"><td><b>${domainName(r.domain)}</b>${couponPill(r.coupon)}</td><td>${scoreBadge(r.score, r.domain)}${r.min_score != null ? `<div class="muted" style="font-size:11px">min ${r.min_score}</div>` : ""}</td><td>${st(r.status)}${r.rejections && r.status === "available" ? `<div class="account-errors">${r.rejections}/5 account errors</div>` : ""}${["error", "needs_attention"].includes(r.status) && r.note ? `<div class="watch-note">${esc(r.note)}</div>` : ""}</td><td class="mono">${dt(r.estimated_drop)}</td><td>${esc(r.confidence || "")}</td><td class="mono">${r.checks}</td><td>${r.every_min} m</td>
      <td>${ago(r.last_checked)}</td><td>${["secured", "lost", "needs_attention"].includes(r.status) ? "—" : ago(r.next_check)}</td><td>${esc(regLabel(r.registrar))}</td><td>${r.mode === "auto" ? "Auto-register" : "Notify only"}</td><td>${esc((r.source || "").toUpperCase())}</td>
      <td class="row gap">${btns(r)}</td></tr>`).join("") || `<tr><td colspan="13" class="muted">Nothing watched yet.</td></tr>`}
      </tbody></table></div>`;
    bindScoreBadges();
    $$("[data-reg]").forEach((b) => (b.onclick = run(async () => { b.disabled = true; const r = await api(`/api/watches/${b.dataset.reg}/register`, { method: "POST" }); toast(r.ok ? "Registered!" : `Not registered: ${r.message}`); PAGE.watch.poll(); })));
    $$("[data-chk]").forEach((b) => (b.onclick = run(async () => { b.disabled = true; await api(`/api/watches/${b.dataset.chk}/check`, { method: "POST" }); PAGE.watch.poll(); })));
    $$("[data-del]").forEach((b) => (b.onclick = run(async () => { await api(`/api/watches/${b.dataset.del}`, { method: "DELETE" }); PAGE.watch.poll(); })));
  },
};

// ---------------------------------------------------------------- domain scoring
const GRADE_CLASS = { "A+": "ok", A: "ok", B: "info", C: "warn", D: "bad", F: "bad" };
function gradeOf(score) { return score >= 85 ? "A+" : score >= 75 ? "A" : score >= 62 ? "B" : score >= 50 ? "C" : score >= 35 ? "D" : "F"; }
function scoreBadge(score, domain) {
  if (score == null) return `<span class="muted">-</span>`;
  const g = gradeOf(score);
  return `<span class="score ${GRADE_CLASS[g]}" ${domain ? `data-why="${esc(domain)}"` : ""} title="Why this score?">${score} <i>${g}</i></span>`;
}
function bindScoreBadges() { $$("[data-why]").forEach((b) => (b.onclick = run(() => showScore(b.dataset.why)))); }
async function readFileB64(file) {
  // big files: chunked base64 so the browser doesn't run out of stack
  const buf = new Uint8Array(await file.arrayBuffer());
  let out = "";
  for (let i = 0; i < buf.length; i += 0x8000) out += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return btoa(out);
}
async function showScore(domain) {
  const r = await api(`/api/score/domain/${encodeURIComponent(domain)}`);
  const b = r.breakdown;
  const pill = Object.entries(b.pillars).map(([k, p]) => `<div class="stat ${k === "risk" ? (p.points < 0 ? "bad" : "") : ""}"><div class="k">${esc(p.label)}</div><div class="v">${p.points}${p.max ? `<small class="muted">/${p.max}</small>` : ""}</div>${p.max ? bar((p.points / p.max) * 100) : ""}</div>`).join("");
  const rows = b.factors.map((f) => `<tr class="${f.points < 0 ? "neg" : f.points > 0 ? "pos" : ""}"><td>${esc(f.name)}<div class="muted" style="font-size:11px">${esc(f.category)}${f.kind !== "auto" ? ` · ${esc(f.kind)}` : ""}</div></td><td>${esc(f.note)}</td><td class="mono" style="text-align:right">${f.pillar === "info" ? "" : (f.points > 0 ? "+" : "") + f.points}</td></tr>`).join("");
  const look = r.lookup ? Object.entries(r.lookup).filter(([k]) => k !== "taken_list").map(([k, v]) => `<span class="chip">${esc(k.replace("_", " "))}: <b>${esc(Array.isArray(v) ? v.join(", ") || "-" : v)}</b></span>`).join(" ") : "";
  const met = Object.entries(r.metrics || {}).map(([k, v]) => `<span class="chip">${esc(k.replace("_", " "))}: <b>${esc(v)}</b></span>`).join(" ");
  const box = document.createElement("div");
  box.className = "modal";
  box.innerHTML = `<div class="card modal-card">
    <div class="row between"><h3 style="margin:0">${domainName(r.domain)} ${scoreBadge(r.score)}</h3><button class="btn sm ghost" data-close>Close</button></div>
    <p><b>${esc(r.type)}</b>${r.words ? ` · ${esc(r.words.split(" ").join(" + "))}` : ""} · ${esc(r.verdict)}</p>
    ${b.offline_only ? `<p class="muted">Scored from the name alone. <b>Deep check</b> adds free registry facts (age, other extensions taken); importing a CSV adds backlinks, search volume and sales.</p>` : ""}
    <div class="stats">${pill}</div>
    ${look ? `<p class="row gap">${look}</p>` : ""}${met ? `<p class="row gap">${met}</p>` : ""}
    <div class="table-wrap" style="max-height:46vh;margin-top:10px"><table><thead><tr><th>Parameter</th><th>Finding</th><th style="text-align:right">Points</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="row gap" style="margin-top:12px"><button class="btn" data-deep>Deep check (free RDAP)</button><button class="btn primary" data-watch>Watch &amp; auto-register</button></div>
  </div>`;
  document.body.appendChild(box);
  const close = () => box.remove();
  box.onclick = (e) => { if (e.target === box || e.target.dataset.close !== undefined) close(); };
  $("[data-deep]", box).onclick = run(async (e) => { e.target.disabled = true; e.target.textContent = "Checking…"; await api("/api/score/deep", { method: "POST", body: { domains: [domain] } }); close(); showScore(domain); });
  $("[data-watch]", box).onclick = () => { close(); S.prefillWatch = domain; go("watch"); };
}

PAGE.score = {
  async render() {
    const set = await api("/api/score/settings");
    S.factorCount = set.factors;
    if (S.page !== "score") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="card muted">Scores every name from 0 to 100 using <b>${S.factorCount || "100+"} parameters</b> that domain investors use: extension, length, real words, commercial keywords, city + service, pronounceability, numeric and short-letter patterns, trademark and typo risks. It runs offline, with no AI and no paid services. Change any parameter's weight under <a data-go="rules">Scoring rules</a>.</div>
      <div class="card"><h3>Score a drop list</h3>
        <div class="grid g2">
          <label>Domains (paste a list, or any text or CSV that contains them)<textarea id="sc-text" placeholder="carinsurance.com&#10;dallasroofing.com&#10;zorvex.io"></textarea></label>
          <div class="stack">
            <label>…or open a file (.txt, .csv, .json, or a .zip of them, e.g. a daily deleting-domains list)<input id="sc-file" type="file" accept=".txt,.csv,.json,.zip,.tsv,text/plain"></label>
            <div class="row gap"><button class="btn primary" id="sc-go">Score</button><button class="btn" id="sc-hist">Show saved scores</button><button class="btn ghost danger" id="sc-clear">Clear saved</button></div>
            <details><summary class="muted">Add numbers from other tools (backlinks, search volume, CPC, sales…)</summary>
              <p class="muted">Import a CSV with a <b>domain</b> column and any of: backlinks/BL, referring domains/RD, search volume, CPC, Wayback/WB year, snapshots, comps, TLD count, traffic, appraisal/EstiBot, end users, DA/DR, last sale, backorders, spam score, blacklisted, trademark. Those names then score with market signals too.</p>
              <input id="sc-metrics" type="file" accept=".csv,.tsv,.txt">
            </details>
            <details ${set.sales?.keywords || set.sales?.extensions ? "open" : ""}><summary class="muted">Real sales statistics (e.g. NameBio keyword and extension stats)</summary>
              <p class="muted">Import a <b>keyword</b> stats CSV (sales count and average price per keyword, at the start, end or as the whole name) and/or an <b>extension</b> stats CSV. Every word in a name is then scored on its real retail sales. The data stays in your own database; import only files you're licensed to use. You can also drop the CSVs into a <code>sales</code> folder next to DropCatch (or next to its database); they're imported automatically on start.</p>
              <p id="sc-sales-state">${set.sales?.keywords || set.sales?.extensions ? `Loaded: <b>${(set.sales.keywords || 0).toLocaleString()}</b> keywords, <b>${(set.sales.extensions || 0).toLocaleString()}</b> extensions. <button class="btn sm ghost danger" id="sc-sales-clear">Remove</button>` : `<span class="muted">Nothing loaded.</span>`}</p>
              <input id="sc-sales" type="file" accept=".csv" multiple>
              <p class="muted">${set.namebio?.enabled ? `Updated daily from <a href="https://namebio.com" target="_blank" rel="noopener">NameBio.com</a>'s free statistics${set.namebio.updated ? ` (last: ${esc(set.namebio.updated.slice(0, 10))})` : ""}.` : `Daily updates from <a href="https://namebio.com" target="_blank" rel="noopener">NameBio.com</a> are off.`} <button class="btn sm ghost" id="sc-sales-nb">Update now</button>${set.namebio?.message ? ` <span class="err">${esc(set.namebio.message)}</span>` : ""}</p>
            </details>
            <div class="switch"><div><b>Only auto-register good names</b><div class="muted">Auto-register watches skip names under the minimum score (each watch can set its own).</div></div>${toggle("sc-gate", set.gate)}</div>
            <label>Minimum score for auto-register<input id="sc-gate-min" type="number" min="0" max="100" value="${set.min_score}"></label>
          </div>
        </div>
      </div>
      <div class="card" id="fd-card"></div>
      <div id="sc-stats"></div>
      <div class="card" id="sc-results"><p class="muted">Paste or open a list to score it.</p></div>
    </div>`;
    $("[data-go]").onclick = () => go("rules");
    const show = (res) => { S.score.rows = res.rows; S.score.total = res.total; S.score.grades = res.grades || null; S.score.sel = new Set(); PAGE.score.table(); };
    $("#sc-go").onclick = run(async () => {
      const f = $("#sc-file").files[0];
      const btn = $("#sc-go"); btn.disabled = true; btn.textContent = "Scoring… (a million names takes about a minute)";
      try {
        const body = f ? { b64: await readFileB64(f), filename: f.name, limit: 5000 } : { text: $("#sc-text").value, limit: 5000 };
        show(await api("/api/score", { method: "POST", body }));
      } finally { btn.disabled = false; btn.textContent = "Score"; }
    });
    $("#sc-hist").onclick = run(async () => { const rows = await api("/api/score/history?limit=5000"); show({ rows, total: rows.length }); });
    $("#sc-clear").onclick = run(async () => { if (!confirm("Delete all saved scores?")) return; await api("/api/score/history", { method: "DELETE" }); show({ rows: [], total: 0 }); });
    $("#sc-metrics").onchange = run(async (e) => { const f = e.target.files[0]; if (!f) return; const r = await api("/api/score/metrics", { method: "POST", body: { b64: await readFileB64(f) } }); toast(`Imported numbers for ${r.imported} domain(s). Score the list again to use them.`); });
    $("#sc-sales").onchange = run(async (e) => {
      for (const f of e.target.files) {
        toast(`Importing ${f.name}…`);
        const r = await api("/api/score/sales", { method: "POST", body: { b64: await readFileB64(f) } });
        toast(`Imported ${r.rows.toLocaleString()} ${r.kind} from ${f.name}. Score the list again to use them.`);
      }
      PAGE.score.render();
    });
    $("#sc-sales-nb").onclick = run(async () => { toast("Downloading NameBio statistics…"); await api("/api/score/sales/namebio", { method: "POST" }); PAGE.score.render(); });
    $("#sc-sales-clear")?.addEventListener("click", run(async () => { await api("/api/score/sales", { method: "DELETE" }); PAGE.score.render(); }));
    $("#sc-gate").onclick = run(async (e) => { const on = !e.target.classList.contains("on"); await api("/api/score/settings", { method: "PUT", body: { gate: on } }); e.target.classList.toggle("on", on); toast(on ? "Auto-register now skips low scores" : "Score gate off"); });
    $("#sc-gate-min").onchange = run(async (e) => { await api("/api/score/settings", { method: "PUT", body: { min_score: +e.target.value } }); toast("Saved"); });
    if (S.score.rows.length) PAGE.score.table();
    PAGE.score.feed();
  },
  async feed() {
    const box = $("#fd-card"); if (!box) return;
    const { config: c, state: st } = await api("/api/feed");
    const regs = (S.accounts || []).filter((a) => a.enabled);
    const when = (t) => t ? new Date(t).toLocaleString() : "";
    const status = st.running ? `<b>Running now…</b> downloading about 70 MB and scoring about a million names; this takes a minute or two.`
      : st.finished ? (st.ok ? `Last run ${when(st.finished)}: scored <b>${(st.total || 0).toLocaleString()}</b> names, <b>${st.kept}</b> at ${c.min_score}+${st.watched ? `, ${st.watched} added to Auto-register` : ""}.`
        : `<span class="err">Last run ${when(st.finished)} failed: ${esc(st.message)}</span>`) : `<span class="muted">Not run yet.</span>`;
    box.innerHTML = `<div class="row between"><h3 style="margin:0">Daily list: GoDaddy expired auctions</h3>${toggle("fd-on", c.enabled)}</div>
      <p class="muted">Every day, download GoDaddy's public list of expired and closeout auctions (about 1.1 million names, no account needed), score it, and keep the best. You can bid on them at GoDaddy now, or let Auto-register try to catch any that go unsold and drop.</p>
      <div class="form">
        <label>Run daily at (UTC hour)<input id="fd-hour" type="number" min="0" max="23" value="${c.hour_utc}"></label>
        <label>Keep names scoring at least<input id="fd-min" type="number" min="0" max="100" value="${c.min_score}"></label>
        <label>Keep at most<input id="fd-top" type="number" min="1" max="5000" value="${c.top}"></label>
        <label class="inline"><input type="checkbox" id="fd-email" ${c.email ? "checked" : ""}> Email me the list</label>
        <label class="inline"><input type="checkbox" id="fd-watch" ${c.auto_watch ? "checked" : ""}> Add them to Auto-register</label>
        <label>…using<select id="fd-reg">${(regs.length ? regs : [{ registrar: "dryrun", label: "Dry run (simulated)" }]).map((a) => `<option value="${a.registrar}" ${a.registrar === c.watch_registrar ? "selected" : ""}>${esc(a.label || (S.registrars.find((r) => r.key === a.registrar) || {}).label || a.registrar)}</option>`).join("")}</select></label>
      </div>
      <div class="row gap" style="margin-top:8px"><button class="btn" id="fd-save">Save</button><button class="btn primary" id="fd-run" ${st.running ? "disabled" : ""}>Run now</button>${st.kept ? `<button class="btn ghost" id="fd-show">Show today's list</button>` : ""}</div>
      <p id="fd-status" style="margin-bottom:0">${status}</p>`;
    const body = () => ({ enabled: $("#fd-on").classList.contains("on"), hour_utc: +$("#fd-hour").value, min_score: +$("#fd-min").value, top: +$("#fd-top").value, email: $("#fd-email").checked, auto_watch: $("#fd-watch").checked, watch_registrar: $("#fd-reg").value });
    const save = async () => api("/api/feed", { method: "PUT", body: body() });
    $("#fd-on").onclick = run(async (e) => { e.target.classList.toggle("on"); await save(); toast(e.target.classList.contains("on") ? `Daily list on: runs every day at ${$("#fd-hour").value}:00 UTC` : "Daily list off"); });
    $("#fd-save").onclick = run(async () => { await save(); toast("Saved"); });
    $("#fd-run").onclick = run(async () => { await save(); await api("/api/feed/run", { method: "POST" }); toast("Downloading today's list…"); PAGE.score.feed(); });
    $("#fd-show")?.addEventListener("click", run(async () => {
      const r = await api("/api/feed?rows=true");
      S.score.rows = r.state.rows || []; S.score.total = r.state.total || 0; S.score.grades = r.state.grades || null; S.score.sel = new Set();
      PAGE.score.table();
    }));
    clearTimeout(S.feedTimer);
    if (st.running) S.feedTimer = setTimeout(() => S.page === "score" && PAGE.score.feed(), 3000);
  },
  table() {
    const sc = S.score;
    const types = [...new Set(sc.rows.map((r) => r.type))].sort();
    const tlds = [...new Set(sc.rows.map((r) => r.domain.split(".").slice(1).join(".")))].sort();
    let shown = sc.rows.filter((r) => r.score >= sc.min && (!sc.type || r.type === sc.type) && (!sc.tld || r.domain.endsWith("." + sc.tld)) && (!sc.q || r.domain.includes(sc.q)));
    shown = colSort("score", shown);
    const grades = sc.grades ? { ...sc.grades } : {};
    if (!sc.grades) sc.rows.forEach((r) => { const g = r.grade || gradeOf(r.score); grades[g] = (grades[g] || 0) + 1; });
    $("#sc-stats").html = (sc.total > sc.rows.length ? `<div class="muted" style="margin-bottom:6px">Grades count all ${sc.total.toLocaleString()} names; the table lists the best ${sc.rows.length.toLocaleString()}.</div>` : "") + stats([["Scored", sc.total], ["A+ / A", (grades["A+"] || 0) + (grades.A || 0), "ok"], ["B", grades.B || 0], ["C", grades.C || 0, "warn"], ["D / F", (grades.D || 0) + (grades.F || 0), "bad"], ["Shown", shown.length]]);
    const auc = sc.rows.some((r) => r.bids !== undefined);
    const tl = sc.rows.some((r) => r.tlds !== undefined && r.tlds !== null);
    const opt = (vals, cur) => `<option value="">All</option>` + vals.map((v) => `<option ${v === cur ? "selected" : ""}>${esc(v)}</option>`).join("");
    const lim_score = lim("score", JSON.stringify([sc.min, sc.type, sc.tld, sc.q, CSORT.score]), 1500, () => PAGE.score.table());
    $("#sc-results").html = `
      <div class="form" style="margin-bottom:10px">
        <label><span>Minimum score: <b id="sc-min-v" class="mono">${sc.min}</b></span><input id="sc-min" type="range" min="0" max="100" value="${sc.min}"></label>
        <label>Type<select id="sc-type">${opt(types, sc.type)}</select></label>
        <label>Extension<select id="sc-tld">${opt(tlds, sc.tld)}</select></label>
        <label>Search<input id="sc-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(sc.q)}" placeholder="contains…"></label>
      </div>
      <div class="row gap" style="margin-bottom:8px"><span class="muted"><b id="sc-nsel">${sc.sel.size}</b> selected</span>
        <button class="btn sm primary" data-send="watch">Watch &amp; auto-register</button><button class="btn sm" data-send="race">Race now</button>
        <button class="btn sm" id="sc-deep" title="Free RDAP lookups: age, registrar, nameservers and which other extensions are taken (max 50 names)">Deep check</button>
        <button class="btn sm ghost" id="sc-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:62vh"><table data-sk="score"><thead><tr><th><input type="checkbox" id="sc-all"></th><th>Domain</th><th>Score</th><th>Type</th><th>Words</th>${tl ? `<th title="Same name registered in other extensions">TLDs</th>` : ""}${auc ? "<th>GoDaddy auction</th>" : ""}<th>Verdict</th></tr></thead><tbody>
      ${shown.slice(0, lim_score).map((r) => `<tr><td><input type="checkbox" data-pick="${esc(r.domain)}" ${sc.sel.has(r.domain) ? "checked" : ""}></td><td><b>${domainName(r.domain)}</b></td><td>${scoreBadge(r.score, r.domain)}</td><td>${esc(r.type)}</td><td class="muted">${esc(Array.isArray(r.words) ? r.words.join(" + ") : (r.words || "").split(" ").join(" + "))}</td>${tl ? tldCell(r) : ""}${auc ? `<td style="font-size:12px">${r.link ? `<a href="${esc(r.link)}" target="_blank" rel="noopener">${esc(r.auction || "")} ${esc(r.price || "")}</a>` : ""} · ${r.bids ?? 0} bids<br><span class="muted">ends ${esc(String(r.ends || "").slice(0, 16).replace("T", " "))} · value ${esc(r.value || "-")}</span></td>` : ""}<td class="muted" style="font-size:12px">${esc(r.verdict)}</td></tr>`).join("") || `<tr><td colspan="8" class="muted">No names at this score. Lower the minimum.</td></tr>`}
      ${moreRow("score", shown.length, 1500, 12)}</tbody></table></div>${shown.length > 1500 ? `<p class="muted">Showing the top 1,500 of ${shown.length}. Raise the minimum or filter to narrow it.</p>` : ""}${sc.total > sc.rows.length ? `<p class="muted">The list had ${sc.total.toLocaleString()} names; the best ${sc.rows.length.toLocaleString()} are listed. All are saved under "Show saved scores".</p>` : ""}`;
    const re = () => PAGE.score.table();
    $("#sc-min").oninput = (e) => { $("#sc-min-v").textContent = e.target.value; };
    $("#sc-min").onchange = (e) => { sc.min = +e.target.value; localStorage.dcScoreMin = sc.min; re(); };
    $("#sc-type").onchange = (e) => { sc.type = e.target.value; re(); };
    $("#sc-tld").onchange = (e) => { sc.tld = e.target.value; re(); };
    $("#sc-q").onchange = (e) => { sc.q = e.target.value.trim().toLowerCase(); re(); };
    $$("[data-pick]").forEach((c) => (c.onchange = () => { c.checked ? sc.sel.add(c.dataset.pick) : sc.sel.delete(c.dataset.pick); $("#sc-nsel").textContent = sc.sel.size; }));
    $("#sc-all").onchange = (e) => { shown.slice(0, 1500).forEach((r) => (e.target.checked ? sc.sel.add(r.domain) : sc.sel.delete(r.domain))); $$("[data-pick]").forEach((c) => { c.checked = e.target.checked; }); $("#sc-nsel").textContent = sc.sel.size; };
    const picked = () => { if (!sc.sel.size) throw new Error("Tick some names first"); return [...sc.sel]; };
    $$("[data-send]").forEach((b) => (b.onclick = run(() => {
      const names = picked().join("\n");
      if (b.dataset.send === "watch") { S.prefillWatch = names; go("watch"); } else { S.race.domains = names; localStorage.dcDomains = names; go("race"); }
    })));
    $("#sc-deep").onclick = run(async (e) => {
      const names = picked().slice(0, 50);
      e.target.disabled = true; e.target.textContent = `Checking ${names.length}…`;
      try {
        const out = await api("/api/score/deep", { method: "POST", body: { domains: names } });
        const by = Object.fromEntries(out.map((r) => [r.domain, r]));
        sc.rows = sc.rows.map((r) => by[r.domain] ? { ...r, ...by[r.domain], grade: by[r.domain].grade } : r).sort((a, b) => b.score - a.score);
        toast(`Deep-checked ${out.length} name(s)`); re();
      } finally { e.target.disabled = false; }
    });
    $("#sc-csv").onclick = () => {
      const csvRows = [["domain", "score", "grade", "type", "words", "verdict", "auction", "price", "bids", "ends", "value", "link"], ...shown.map((r) => [r.domain, r.score, r.grade || gradeOf(r.score), r.type, Array.isArray(r.words) ? r.words.join(" ") : r.words || "", r.verdict, r.auction, r.price, r.bids, r.ends, r.value, r.link])];
      const blob = new Blob([csvRows.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "scored-domains.csv"; a.click();
    };
    bindScoreBadges();
  },
};

// ---------------------------------------------------------------- daily drops: names to register by hand
// Bonus points beside the score (not part of it): the name is also taken in the major extensions.
const BONUS_PTS = { com: 3, ai: 3, io: 3, net: 2, org: 2, app: 2, co: 1.5 };
function tldBonus(r) {
  if (!Array.isArray(r.tld_list)) return null;
  if (r.tld_bonus !== undefined && r.tld_bonus !== null) return +r.tld_bonus;
  let p = r.tld_list.reduce((a, t) => a + (BONUS_PTS[t] ?? 0.5), 0);
  if (["ai", "io", "net", "org", "app"].filter((t) => r.tld_list.includes(t)).length >= 3) p += 2;
  return p;
}
function bonusTag(r) {
  const b = tldBonus(r);
  if (!b) return "";
  const tip = `Bonus, not part of the score: also taken in .${r.tld_list.join(", .")}. .com/.ai/.io +3, .net/.org/.app +2, .co +1.5, others +0.5, and +2 when 3+ of .ai/.io/.net/.org/.app are taken.`;
  return ` <span class="pill" style="color:var(--ok,#13915f);font-weight:600" title="${esc(tip)}">+${b % 1 ? b.toFixed(1) : b}</span>`;
}
// How many other extensions of the name are registered. GoDaddy's files give the number; elsewhere the app asks
// the registries, and says how many answered.
function tldCell(r) {
  if (r.tlds === undefined || r.tlds === null) return `<td class="muted" title="Not counted: only the best names are looked up">–</td>`;
  const n = +r.tlds;
  const color = n >= 5 ? "var(--ok,#13915f)" : n >= 2 ? "inherit" : "var(--muted,#888)";
  if (Array.isArray(r.all_list)) {  // one count: registries where they answer (exact), DNS for the rest of the top 50
    const tip = `Taken in ${n} of the ${r.all_checked} extensions that answered${r.all_list.length ? ": ." + r.all_list.join(", .") : ""}.`
      + ` .net .org .io .ai .co .info .biz .app are asked at their registries (exact); the rest of the top 50 over DNS (a name registered without nameservers reads as free).`
      + (r.all_checked < r.all_of ? ` ${r.all_of - r.all_checked} didn't answer.` : "") + (tldBonus(r) ? ` Bonus +${tldBonus(r)} beside the score (not in it).` : "");
    return `<td class="mono" title="${esc(tip)}" style="white-space:nowrap"><b style="color:${color}">${n}</b><span class="muted">/${r.all_checked}</span></td>`;
  }
  const tip = r.tld_list ? `Other extensions taken (of .com .net .org .io .ai .co .info .biz .us .app): ${r.tld_list.join(", ") || "none"}${r.tld_checked < r.tld_of ? ` (${r.tld_of - r.tld_checked} registries didn't answer)` : ""}${tldBonus(r) ? `. Bonus +${tldBonus(r)} (shown beside the score, not in it)` : ""}`
    : `Registered in ${r.tlds} other extension(s), any extension (Estibot's count in GoDaddy's file)`;
  return `<td class="mono" title="${esc(tip)}"><b style="color:${color}">${n}</b>${r.tld_list && r.tld_checked < r.tld_of ? `<span class="muted">/${r.tld_checked}</span>` : ""}</td>`;
}
const DROP_ST = { available: "free now", taken: "taken", expired: "expired (grace)", redemption: "redemption", pending_delete: "pending delete", unknown: "unknown", "not checked": "not checked", secured: "registered", registering: "registering", lost: "lost" };
PAGE.drops = {
  async render() {
    if (S.page !== "drops") return; // left this page while it loaded
    $("#page").innerHTML = `<div class="stack"><div id="dr-stats"></div><div class="card" id="dr-list"></div><div class="card" id="dr-cfg"></div></div>`;
    if (CACHE.drops) PAGE.drops.load(CACHE.drops).catch(() => {}); // last data first, so the page is instant
    await PAGE.drops.load();
  },
  async load(cached) {
    if (!$("#dr-list")) return;
    const { config: c, state: st, auto_min: amin } = cached || (CACHE.drops = await api("/api/drops?rows=true"));
    S.drops.cfg = c; S.drops.st = st; S.drops.amin = amin;
    const rows = st.rows || [];
    const free = rows.filter((r) => r.kind === "dropped" && r.status === "available");
    const soon = rows.filter((r) => r.kind === "expiring");
    $("#dr-stats").html = stats([["Names on today's lists", (st.total || 0).toLocaleString()], ["Kept (score " + c.min_score + "+)", rows.length], ["Free to register now", free.length, "ok"], ["Expiring soon", soon.length], ["Registered for you", st.bought || 0]]);
    PAGE.drops.cfg(c, st, amin);
    PAGE.drops.table();
    clearTimeout(S.dropTimer);
    if (st.running) S.dropTimer = setTimeout(() => S.page === "drops" && PAGE.drops.load(), 3000);
  },
  table() {
    const d = S.drops, ds = d.st || {}, rows = ds.rows || [];
    const when = (t) => t ? new Date(t).toLocaleString() : "";
    const views = [["free", "Free to register now"], ["expiring", "Expiring soon"], ["all", "Everything kept"]];
    const pick = (r) => d.view === "free" ? r.kind === "dropped" && ["available", "secured", "registering"].includes(r.status) : d.view === "expiring" ? r.kind === "expiring" : true;
    const tlds = [...new Set(rows.map((r) => r.domain.split(".").slice(1).join(".")))].sort();
    let shown = rows.filter((r) => pick(r) && r.score >= d.min && (!d.mintld || (r.tlds ?? -1) >= d.mintld) && (!d.tld || r.domain.endsWith("." + d.tld)) && (!d.q || r.domain.includes(d.q)));
    shown = colSort("drops", shown);
    const status = ds.running ? `<b>Running now…</b> downloading the lists, scoring every name and asking the registry about the best ones.`
      : ds.finished ? (ds.ok ? `Last run ${when(ds.finished)}${ds.imported ? ` (imported ${esc(ds.imported)})` : ""}.` : `<span class="err">Last run ${when(ds.finished)} failed: ${esc(ds.message)}</span>`) : `<span class="muted">No lists yet: press Run now, or import a list below.</span>`;
    const regs = regOptions(d.cfg?.registrar);
    const lim_drops = lim("drops", JSON.stringify([d.view, d.min, d.mintld, d.tld, d.q, CSORT.drops]), 1500, () => PAGE.drops.table());
    $("#dr-list").html = `<div class="row between"><div class="tabs">${views.map(([k, l]) => `<span class="tab ${d.view === k ? "on" : ""}" data-dv="${k}">${l}</span>`).join("")}</div>
        <div class="row gap"><button class="btn primary" id="dr-run" ${ds.running ? "disabled" : ""}>Run now</button></div></div>
      <p style="margin:6px 0">${status}${(ds.sources || []).filter((x) => !x.ok).map((x) => `<br><span class="err">${esc(x.name)}: ${esc(x.message)}</span>`).join("")}</p>
      <p class="muted" style="margin-top:0">${d.view === "free" ? "These dropped and the registry says nobody holds them: anyone can register them at the normal price, so pick the ones you want soon. Use Recheck before buying if the list is a few hours old." : d.view === "expiring" ? "Not free yet: these will drop if the owner doesn't renew. Watch a name and the app emails you, or catches it, when it drops." : "Every name kept from today's lists, best first."}</p>
      <div class="row gap wrap"><label class="inline">Min score <input id="dr-min" type="number" min="0" max="100" value="${d.min}" style="width:70px"></label>
        <label class="inline">Extension <select id="dr-tld"><option value="">all</option>${tlds.map((t) => `<option ${t === d.tld ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
        <label class="inline">TLDs at least <input id="dr-mintld" type="number" min="0" max="9" value="${d.mintld || 0}" style="width:56px"></label>
        <label class="inline">Contains <input id="dr-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(d.q)}" style="width:120px"></label>
        <label class="inline">Register with <select id="dr-reg">${regs}</select></label>
        <button class="btn sm" id="dr-recheck">Recheck shown</button><button class="btn sm" id="dr-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:62vh"><table data-sk="drops"><thead><tr><th>Domain</th><th>Score</th><th title="Same name registered in other extensions">TLDs</th><th>Type</th><th>Registry</th><th>Drops</th><th>List</th><th>Verdict</th><th></th></tr></thead><tbody>
      ${shown.slice(0, lim_drops).map((r) => `<tr><td><b>${domainName(r.domain)}</b></td><td style="white-space:nowrap">${scoreBadge(r.score, r.domain)}${bonusTag(r)}</td>${tldCell(r)}<td>${esc(r.type)}</td>
        <td>${st(DROP_ST[r.status] || r.status)}${r.checked ? `<div class="muted" style="font-size:11px">${ago(r.checked)}</div>` : ""}</td>
        <td class="muted">${r.drop || r.drop_day ? esc((r.drop || r.drop_day).slice(0, 10)) : ""}${r.drop_order ? `<br><span style="font-size:11px" title="Place in the registry's deletion run (NameBio.com)">#${r.drop_order.toLocaleString()}</span>` : ""}</td><td class="muted" style="font-size:12px">${esc(r.source || "")}</td>
        <td class="muted" style="font-size:12px">${esc(r.verdict)}</td>
        <td class="row gap">${r.status === "available" ? `<button class="btn sm primary" data-dreg="${esc(r.domain)}">Register</button>` : ""}
          ${r.kind === "expiring" && !["available", "taken", "secured"].includes(r.status) ? `<button class="btn sm" data-dwatch="${esc(r.domain)}">Watch</button>` : ""}
          <button class="btn sm ghost" data-dchk="${esc(r.domain)}">Recheck</button></td></tr>`).join("") || `<tr><td colspan="9" class="muted">${rows.length ? "Nothing here at this filter." : "Run the lists to see names."}</td></tr>`}
      ${moreRow("drops", shown.length, 1500, 9)}</tbody></table></div>${shown.length > 1500 ? `<p class="muted">Showing the top 1,500 of ${shown.length}.</p>` : ""}`;
    const re = () => PAGE.drops.table();
    $$("[data-dv]").forEach((t) => (t.onclick = () => { d.view = t.dataset.dv; re(); }));
    $("#dr-min").onchange = (e) => { d.min = +e.target.value; re(); };
    $("#dr-tld").onchange = (e) => { d.tld = e.target.value; re(); };
    $("#dr-q").onchange = (e) => { d.q = e.target.value.trim().toLowerCase(); re(); };
    $("#dr-mintld").onchange = (e) => { d.mintld = +e.target.value; re(); };
    $("#dr-run").onclick = run(async () => { await api("/api/drops/run", { method: "POST" }); toast("Downloading today's drop lists…"); setTimeout(() => PAGE.drops.load(), 800); });
    const recheck = async (names) => {
      const out = await api("/api/drops/recheck", { method: "POST", body: { domains: names } });
      const by = Object.fromEntries(out.map((r) => [r.domain, r]));
      d.st.rows = rows.map((r) => by[r.domain] || r); re();
      return out;
    };
    $("#dr-recheck").onclick = run(async (e) => { const names = shown.slice(0, 300).map((r) => r.domain); if (!names.length) return; e.target.disabled = true; e.target.textContent = `Checking ${names.length}…`; try { await recheck(names); toast(`Rechecked ${names.length} name(s)`); } finally { e.target.disabled = false; } });
    $$("[data-dchk]").forEach((b) => (b.onclick = run(async () => { b.disabled = true; const [r] = await recheck([b.dataset.dchk]); toast(`${r.domain}: ${DROP_ST[r.status] || r.status}`); })));
    $$("[data-dreg]").forEach((b) => (b.onclick = run(async () => {
      const reg = $("#dr-reg").value;
      if (!confirm(`Register ${b.dataset.dreg} now with ${regLabel(reg)}? This buys the name.`)) return;
      b.disabled = true; b.textContent = "Registering…";
      const r = await api("/api/drops/register", { method: "POST", body: { domain: b.dataset.dreg, registrar: reg } });
      toast(r.ok ? `Registered ${b.dataset.dreg}` : `${b.dataset.dreg}: ${r.status}${r.message ? " · " + r.message : ""}`);
      PAGE.drops.load();
    })));
    $$("[data-dwatch]").forEach((b) => (b.onclick = run(async () => {
      await api("/api/watches", { method: "POST", body: { domains: b.dataset.dwatch, every_min: 60, registrar: $("#dr-reg").value, mode: "notify", auto_window: false } });
      b.disabled = true; b.textContent = "Watching"; toast(`Watching ${b.dataset.dwatch}: you'll get an email when it drops`);
    })));
    $("#dr-csv").onclick = () => {
      const csvRows = [["domain", "score", "grade", "bonus", "tlds_taken", "tlds_answered", "tlds_list", "type", "registry", "drops", "list", "verdict"], ...shown.map((r) => [r.domain, r.score, r.grade, tldBonus(r) ?? "", r.tlds, r.all_checked ?? r.tld_checked ?? "", (r.all_list || r.tld_list || []).join(" "), r.type, r.status, r.drop, r.source, r.verdict])];
      const blob = new Blob([csvRows.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "daily-drops.csv"; a.click();
    };
    bindScoreBadges();
  },
  cfg(c, st, amin) {
    $("#dr-cfg").html = `<div class="row between"><h3 style="margin:0">Drop lists</h3><label class="inline">Run every day ${toggle("dr-on", c.enabled)}</label></div>
      <p class="muted">Lists of names that dropped yesterday (free to register now) and names expiring soon. Add any address that serves a CSV or TXT list, such as a drop-list service you subscribe to, or import a file you downloaded yourself (an ExpiredDomains.net member export works).</p>
      <table><thead><tr><th>Use</th><th>Name</th><th>Address</th><th>Kind</th><th></th></tr></thead><tbody id="dr-src">
      ${c.sources.map((s, i) => `<tr><td><input type="checkbox" data-sen="${i}" ${s.enabled ? "checked" : ""}></td><td>${esc(s.name)}</td><td class="mono" style="font-size:11px;word-break:break-all">${esc(s.url)}</td><td>${esc(s.kind)}</td><td><button class="btn sm danger" data-sdel="${i}">×</button></td></tr>`).join("")}
      <tr><td></td><td><input id="dr-sname" placeholder="Name"></td><td><input id="dr-surl" placeholder="https://…/list.csv" style="width:100%"></td><td><select id="dr-skind"><option value="dropped">dropped</option><option value="expiring">expiring</option></select></td><td><button class="btn sm" id="dr-sadd">Add</button></td></tr>
      </tbody></table>
      <div class="form" style="margin-top:10px">
        <label>Run daily at (UTC hour)<input id="dr-hour" type="number" min="0" max="23" value="${c.hour_utc}"></label>
        <label>Keep names scoring at least<input id="dr-kmin" type="number" min="0" max="100" value="${c.min_score}"></label>
        <label>Keep at most<input id="dr-top" type="number" min="1" max="5000" value="${c.top}"></label>
        <label>Ask the registry about the best<input id="dr-chk" type="number" min="0" max="2000" value="${c.check_top}"></label>
        <label>Count other extensions for the best<input id="dr-tldtop" type="number" min="0" max="1000" value="${c.tld_top}"></label>
        <label>Auto-buy minimum score<input id="dr-amin" type="number" min="0" max="100" value="${amin}"></label>
        <label>Watch expiring names scoring at least<input id="dr-wmin" type="number" min="0" max="100" value="${c.watch_min}"></label>
        <label>Account for registering<select id="dr-acct">${regOptions(c.registrar)}</select></label>
      </div>
      <div class="stack" style="gap:6px;margin-top:10px">
        <label class="inline"><input type="checkbox" id="dr-email" ${c.email ? "checked" : ""}> Email me the list</label>
        <label class="inline"><input type="checkbox" id="dr-auto" ${c.auto_register ? "checked" : ""}> Register free names by themselves when they score at or above the auto-buy minimum</label>
        <label class="inline"><input type="checkbox" id="dr-wexp" ${c.watch_expiring ? "checked" : ""}> Watch the best expiring names and email me when they drop</label>
      </div>
      <p class="muted">The auto-buy minimum is shared with Auto-register (also under Domain scoring). Nothing is bought by itself below it: those names wait for you to review. Each watch can still set its own minimum.</p>
      <div class="row gap"><button class="btn" id="dr-save">Save</button>
        <label class="btn ghost">Import a list file<input type="file" id="dr-file" accept=".csv,.txt,.zip" class="hidden"></label>
        <select id="dr-fkind"><option value="dropped">…of dropped names</option><option value="expiring">…of expiring names</option></select></div>`;
    const sources = () => c.sources.map((s, i) => ({ ...s, enabled: $(`[data-sen="${i}"]`).checked }));
    const body = () => ({ enabled: $("#dr-on").classList.contains("on"), hour_utc: +$("#dr-hour").value, min_score: +$("#dr-kmin").value, top: +$("#dr-top").value, check_top: +$("#dr-chk").value, tld_top: +$("#dr-tldtop").value, email: $("#dr-email").checked, auto_register: $("#dr-auto").checked, watch_expiring: $("#dr-wexp").checked, watch_min: +$("#dr-wmin").value, registrar: $("#dr-acct").value, sources: sources() });
    const save = async (extra = {}) => { S.drops.cfg = await api("/api/drops", { method: "PUT", body: { ...body(), ...extra } }); };
    $("#dr-on").onclick = run(async (e) => { e.target.classList.toggle("on"); await save(); toast(e.target.classList.contains("on") ? `Daily drops on: runs every day at ${$("#dr-hour").value}:00 UTC` : "Daily drops off"); });
    $("#dr-save").onclick = run(async () => { await save(); toast("Saved"); });
    $("#dr-amin").onchange = run(async (e) => {
      const v = Math.min(100, Math.max(0, Math.round(+e.target.value)));
      await api("/api/score/settings", { method: "PUT", body: { min_score: v } });
      S.drops.amin = amin = v; e.target.value = v; toast(`Auto-buy minimum is now ${v}`);
    });
    $("#dr-sadd").onclick = run(async () => { await save({ sources: [...sources(), { name: $("#dr-sname").value.trim(), url: $("#dr-surl").value.trim(), kind: $("#dr-skind").value, enabled: true }] }); toast("List added"); PAGE.drops.cfg(S.drops.cfg, st, amin); });
    $$("[data-sdel]").forEach((b) => (b.onclick = run(async () => { await save({ sources: sources().filter((_, i) => i !== +b.dataset.sdel) }); PAGE.drops.cfg(S.drops.cfg, st, amin); })));
    $("#dr-file").onchange = run(async (e) => {
      const f = e.target.files[0]; if (!f) return;
      await api("/api/drops/import", { method: "POST", body: { b64: await readFileB64(f), filename: f.name, kind: $("#dr-fkind").value } });
      toast(`Scoring ${f.name}…`); setTimeout(() => PAGE.drops.load(), 800);
    });
  },
};

// ---------------------------------------------------------------- expired closeouts (GoDaddy, Dynadot)
const money = (p) => { const n = parseFloat(String(p ?? "").replace(/[^0-9.]/g, "")); return isNaN(n) ? null : n; };
const cash = (v) => (typeof v === "number" ? "$" + v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : (v ?? ""));
PAGE.closeouts = {
  async render() {
    if (S.page !== "closeouts") return; // left this page while it loaded
    $("#page").innerHTML = `<div class="stack"><div id="co-stats"></div><div class="card" id="co-list"></div><div class="card" id="co-cfg"></div></div>`;
    if (CACHE.closeouts) PAGE.closeouts.load(CACHE.closeouts).catch(() => {}); // last data first, so the page is instant
    await PAGE.closeouts.load();
  },
  async load(cached) {
    if (!$("#co-list")) return;
    const r = cached || (CACHE.closeouts = await api("/api/closeouts?rows=true"));
    S.co.data = r;
    const cs = r.state[S.co.src] || {};
    const rows = cs.rows || [];
    $("#co-stats").html = stats([["In the list", (cs.total || 0).toLocaleString()], [`Kept (score ${r.config.min_score}+)`, rows.length, "ok"], ["Scoring 70+", rows.filter((x) => x.score >= 70).length], ["Taken in 5+ other extensions", rows.filter((x) => (x.tlds ?? 0) >= 5).length]]);
    PAGE.closeouts.table(); PAGE.closeouts.cfg();
    clearTimeout(S.coTimer);
    if (Object.values(r.state).some((x) => x.running)) S.coTimer = setTimeout(() => S.page === "closeouts" && PAGE.closeouts.load(), 3000);
  },
  table() {
    const c = S.co, r = c.data, cs = r.state[c.src] || {}, rows = cs.rows || [];
    const when = (t) => t ? new Date(t).toLocaleString() : "";
    const tlds = [...new Set(rows.map((x) => x.domain.split(".").slice(1).join(".")))].sort();
    let shown = rows.filter((x) => x.score >= c.min && (!c.tld || x.domain.endsWith("." + c.tld)) && (!c.q || x.domain.includes(c.q))
      && (!c.maxp || (money(x.price) ?? 0) <= c.maxp) && (!c.mintld || (x.tlds ?? -1) >= c.mintld));
    if (c.sort === "tlds") shown = [...shown].sort((a, b) => (b.tlds ?? -1) - (a.tlds ?? -1) || b.score - a.score);
    if (c.sort === "price") shown = [...shown].sort((a, b) => (money(a.price) ?? 1e9) - (money(b.price) ?? 1e9) || b.score - a.score);
    shown = colSort("co", shown);
    const status = cs.running ? `<b>Running now…</b> ${c.src === "godaddy" ? "downloading about 19 MB and scoring about 270,000 names." : "reading Dynadot's closeout list page by page and scoring it."}`
      : cs.finished ? (cs.ok ? `Last run ${when(cs.finished)}: scored <b>${(cs.total || 0).toLocaleString()}</b> names.` : `<span class="err">Last run ${when(cs.finished)} failed: ${esc(cs.message)}</span>`)
      : `<span class="muted">Not run yet: press Run now.</span>`;
    const blurb = c.src === "godaddy"
      ? "Names nobody bid on in GoDaddy's expired auctions, now Buy Now from $5 (plus the registration fee). First come, first served: open a name to buy it at GoDaddy."
      : "Names nobody bid on in Dynadot's expired auctions. The price drops each day ($30, $15, $5 per Dynadot's help pages), first come, first served: buy them in your Dynadot account.";
    const lim_co = lim("co", JSON.stringify([c.src, c.min, c.tld, c.q, c.maxp, c.mintld, c.sort, CSORT.co]), 1500, () => PAGE.closeouts.table());
    $("#co-list").html = `<div class="row between"><div class="tabs">${Object.entries(r.sources).map(([k, l]) => `<span class="tab ${c.src === k ? "on" : ""}" data-cos="${k}">${esc(l)}</span>`).join("")}</div>
        <button class="btn primary" id="co-run" ${cs.running ? "disabled" : ""}>Run now</button></div>
      <p style="margin:6px 0">${status}</p><p class="muted" style="margin-top:0">${blurb}</p>
      ${c.src === "dynadot" && !r.dynadot_account ? `<p class="err">Add your Dynadot account (API key) under Registrar accounts to load this list.</p>` : ""}
      <div class="row gap wrap"><label class="inline">Min score <input id="co-min" type="number" min="0" max="100" value="${c.min}" style="width:70px"></label>
        <label class="inline">Max price $ <input id="co-maxp" type="number" min="0" value="${c.maxp || ""}" placeholder="any" style="width:80px"></label>
        <label class="inline">TLDs at least <input id="co-mintld" type="number" min="0" max="50" value="${c.mintld || 0}" style="width:56px"></label>
        <label class="inline">Extension <select id="co-tld"><option value="">all</option>${tlds.map((t) => `<option ${t === c.tld ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
        <label class="inline">Contains <input id="co-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(c.q)}" style="width:120px"></label>
        <label class="inline">Sort <select id="co-sort">${[["score", "best score"], ["tlds", "most TLDs taken"], ["price", "lowest price"]].map(([k, l]) => `<option value="${k}" ${c.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <button class="btn sm" id="co-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:62vh"><table data-sk="co"><thead><tr><th>Domain</th><th>Score</th><th>Price</th><th title="Same name registered in other extensions">TLDs</th><th title="Estibot's appraisal, as the list gives it">${c.src === "godaddy" ? "GoDaddy value" : "Estibot value"}</th><th>Age</th><th>Ends</th><th>Type</th><th>Verdict</th></tr></thead><tbody>
      ${shown.slice(0, lim_co).map((x) => `<tr><td><b>${domainName(x.domain, x.link)}</b></td><td style="white-space:nowrap">${scoreBadge(x.score, x.domain)}${bonusTag(x)}</td>
        <td class="mono">${esc(cash(x.price))}${x.currency && x.currency !== "USD" ? " " + esc(x.currency) : ""}</td>${tldCell(x)}
        <td class="mono muted">${esc(x.value ? cash(x.value) : "")}</td><td class="muted">${x.age ? esc(x.age) + "y" : ""}</td>
        <td class="muted" style="font-size:12px">${esc(String(x.ends || "").slice(0, 16).replace("T", " "))}</td><td>${esc(x.type)}</td><td class="muted" style="font-size:12px">${esc(x.verdict)}</td></tr>`).join("")
        || `<tr><td colspan="9" class="muted">${rows.length ? "Nothing here at this filter." : "Run the list to see names."}</td></tr>`}
      ${moreRow("co", shown.length, 1500, 9)}</tbody></table></div>${shown.length > 1500 ? `<p class="muted">Showing the top 1,500 of ${shown.length}.</p>` : ""}`;
    const re = () => PAGE.closeouts.table();
    $$("[data-cos]").forEach((t) => (t.onclick = () => { c.src = t.dataset.cos; PAGE.closeouts.load(); }));
    $("#co-min").onchange = (e) => { c.min = +e.target.value; re(); };
    $("#co-maxp").onchange = (e) => { c.maxp = +e.target.value || 0; re(); };
    $("#co-mintld").onchange = (e) => { c.mintld = +e.target.value; re(); };
    $("#co-tld").onchange = (e) => { c.tld = e.target.value; re(); };
    $("#co-q").onchange = (e) => { c.q = e.target.value.trim().toLowerCase(); re(); };
    $("#co-sort").onchange = (e) => { c.sort = e.target.value; re(); };
    $("#co-run").onclick = run(async () => { await api("/api/closeouts/run", { method: "POST", body: { source: c.src } }); toast(`Loading ${r.sources[c.src]}…`); setTimeout(() => PAGE.closeouts.load(), 800); });
    $("#co-csv").onclick = () => {
      const out = [["domain", "score", "grade", "price", "tlds_taken", "value", "age", "ends", "type", "link", "verdict"], ...shown.map((x) => [x.domain, x.score, x.grade, x.price, x.tlds, x.value, x.age, x.ends, x.type, x.link, x.verdict])];
      const blob = new Blob([out.map((row) => row.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `${c.src}-closeouts.csv`; a.click();
    };
    bindScoreBadges();
  },
  cfg() {
    const k = S.co.data.config;
    $("#co-cfg").html = `<div class="row between"><h3 style="margin:0">Closeout lists</h3><label class="inline">Run every day ${toggle("co-on", k.enabled)}</label></div>
      <p class="muted">GoDaddy publishes its closeouts once a day (around 14:40 UTC), so the default run is at 15:00 UTC. The two lists are kept separately; the app never buys closeouts by itself.</p>
      <div class="form">
        <label>Run daily at (UTC hour)<input id="co-hour" type="number" min="0" max="23" value="${k.hour_utc}"></label>
        <label>Keep names scoring at least<input id="co-kmin" type="number" min="0" max="100" value="${k.min_score}"></label>
        <label>Keep at most (each list)<input id="co-top" type="number" min="1" max="5000" value="${k.top}"></label>
        <label>Count other extensions for the best (Dynadot)<input id="co-tldtop" type="number" min="0" max="1000" value="${k.tld_top}"></label>
      </div>
      <div class="stack" style="gap:6px;margin-top:10px">
        <label class="inline"><input type="checkbox" id="co-gd" ${k.godaddy ? "checked" : ""}> GoDaddy closeouts (public list, no account needed)</label>
        <label class="inline"><input type="checkbox" id="co-dd" ${k.dynadot ? "checked" : ""}> Dynadot expired closeouts (uses your Dynadot API key)</label>
        <label class="inline"><input type="checkbox" id="co-email" ${k.email ? "checked" : ""}> Email me each list</label>
      </div>
      <div class="row gap" style="margin-top:8px"><button class="btn" id="co-save">Save</button></div>`;
    const body = () => ({ enabled: $("#co-on").classList.contains("on"), hour_utc: +$("#co-hour").value, min_score: +$("#co-kmin").value, top: +$("#co-top").value, tld_top: +$("#co-tldtop").value, godaddy: $("#co-gd").checked, dynadot: $("#co-dd").checked, email: $("#co-email").checked });
    const save = async () => { S.co.data.config = await api("/api/closeouts", { method: "PUT", body: body() }); };
    $("#co-on").onclick = run(async (e) => { e.target.classList.toggle("on"); try { await save(); } catch (err) { e.target.classList.toggle("on"); throw err; } toast(e.target.classList.contains("on") ? `Closeout lists on: every day at ${$("#co-hour").value}:00 UTC` : "Closeout lists off"); });
    $("#co-save").onclick = run(async () => { await save(); toast("Saved"); });
  },
};

// ---------------------------------------------------------------- city + service names (their own list: geo value, not the general score)
const GEO_ST = { available: "free now", taken: "taken", expired: "expired (grace)", redemption: "redemption", pending_delete: "pending delete", unknown: "unknown", "not checked": "not checked", "for sale": "for sale", auction: "in auction" };
const geoPop = (n) => (n ? (n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(n)) : "");
const geoBadge = (v) => `<b class="mono" style="color:${v >= 80 ? "var(--ok,#13915f)" : v >= 60 ? "inherit" : "var(--muted,#888)"}" title="Geo value: place size, service, extension, length">${v ?? ""}</b>`;
function geoCsv(rows, cols, file) {
  const out = [cols, ...rows.map((x) => cols.map((c) => x[c]))];
  const blob = new Blob([out.map((r) => r.map((v) => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n")], { type: "text/csv" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file; a.click();
}
PAGE.geo = {
  async render() {
    if (S.page !== "geo") return; // left this page while it loaded
    $("#page").innerHTML = `<div class="stack"><div id="geo-stats"></div><div class="card"><div class="tabs">
      ${[["find", "Find in expired domains"], ["paste", "Paste a list"], ["lists", "Places and services"]].map(([k, l]) => `<span class="tab ${S.geo.view === k ? "on" : ""}" data-gv="${k}">${l}</span>`).join("")}</div>
      <p class="muted" style="margin:6px 0 0">Expired domains built as <b>place + service</b> (KuwaitDiving.com, CaymanCarRental.com, MallorcaPrivateChef.com, AustinPlumber.com), found in the lists the app checks (daily drops, GoDaddy and Dynadot closeouts, GoDaddy's expired auctions) or in a list you paste. Every match is kept whatever its general score, ranked by <b>geo value</b> (place size, service, extension, length), using the places and service words in your database.</p></div>
      <div id="geo-body"></div></div>`;
    $$("[data-gv]").forEach((t) => (t.onclick = () => { S.geo.view = t.dataset.gv; PAGE.geo.render(); }));
    if (CACHE.geo) PAGE.geo.load(CACHE.geo).catch(() => {}); // last data first, so the page is instant
    await PAGE.geo.load();
  },
  async load(cached) {
    if (!$("#geo-body")) return;
    const r = cached || (CACHE.geo = await api("/api/geo?rows=true"));
    S.geo.data = r;
    const f = r.state.find || {}, L = r.lists;
    $("#geo-stats").html = stats([["Places in the database", L.places], ["Service words", L.services], ["Found in today's lists", (f.rows || []).length, "ok"],
      ["Free now", (f.rows || []).filter((x) => x.status === "available").length], ["Dropping soon", (f.rows || []).filter((x) => ["expired", "redemption", "pending_delete"].includes(x.status)).length]]);
    (({ find: PAGE.geo.find, paste: PAGE.geo.paste, lists: PAGE.geo.lists })[S.geo.view] || PAGE.geo.find)();
    clearTimeout(S.geoTimer);
    if (r.state.find.running || (r.state.paste || {}).running) S.geoTimer = setTimeout(() => S.page === "geo" && PAGE.geo.load(), 2500);
  },
  find() {
    const g = S.geo, r = g.data, f = r.state.find || {}, rows = f.rows || [], cfg = r.config;
    const when = (t) => (t ? new Date(t).toLocaleString() : "");
    const cats = [...new Set(rows.map((x) => x.category).filter(Boolean))].sort(), ccs = [...new Set(rows.map((x) => x.cc).filter(Boolean))].sort();
    let shown = rows.filter((x) => (g.weak || (!x.common && !x.doubtful)) && x.score >= g.min && (x.geo ?? 0) >= g.mingeo && (!g.cat || x.category === g.cat)
      && (!g.kind || x.place_kind === g.kind) && (!g.cc || x.cc === g.cc) && (!g.q || x.domain.includes(g.q))
      && (!g.st || (g.st === "dropping" ? ["expired", "redemption", "pending_delete"].includes(x.status) : x.status === g.st)));
    const by = { score: (a, b) => b.score - a.score, pop: (a, b) => (b.pop || 0) - (a.pop || 0), price: (a, b) => (money(a.price) ?? 1e9) - (money(b.price) ?? 1e9) }[g.sort];
    if (by) shown = [...shown].sort(by);
    shown = colSort("geo", shown);
    const status = f.running ? `<b>Running now…</b> ${esc(f.progress || "")}` : f.finished ? (f.ok ? `Last scan ${when(f.finished)}: <b>${(f.total || 0).toLocaleString()}</b> names read, <b>${(f.found || 0).toLocaleString()}</b> city + service names found.`
      : `<span class="err">Last scan ${when(f.finished)} failed: ${esc(f.message)}</span>`) : `<span class="muted">Not scanned yet: press Scan now.</span>`;
    const src = (f.sources || []).map((s) => `${esc(s.name)}: ${s.ok ? `${(s.found || 0).toLocaleString()} of ${(s.names || 0).toLocaleString()}` : `<span class="err">${esc(s.message)}</span>`}`).join(" · ");
    const where = (x) => x.kind === "closeout" ? `${x.source === "dynadot" ? "Dynadot" : "GoDaddy"} closeout ${esc(cash(x.price))}` : x.kind === "auction" ? `GoDaddy auction ${esc(x.price ?? "")}${x.bids ? `, ${x.bids} bids` : ""}` : x.kind === "dropped" ? "dropped" : "expiring";
    const lim_geo = lim("geo", JSON.stringify([g.weak, g.min, g.mingeo, g.cat, g.kind, g.cc, g.q, g.st, g.sort, CSORT.geo]), 2000, () => PAGE.geo.find());
    $("#geo-body").html = `<div class="card"><div class="row between"><h3 style="margin:0">Find in expired domains</h3><button class="btn primary" id="geo-scan" ${f.running ? "disabled" : ""}>Scan now</button></div>
      <p style="margin:6px 0">${status}</p>${src ? `<p class="muted" style="margin-top:0">${src}</p>` : ""}
      <div class="row gap wrap">${Object.entries(r.sources).map(([k, l]) => `<label class="inline"><input type="checkbox" data-gsrc="${k}" ${cfg.sources[k] ? "checked" : ""}> ${esc(l)}${k === "dynadot" && !r.dynadot_account ? ' <span class="muted">(add your Dynadot key)</span>' : ""}</label>`).join("")}</div>
      <div class="row gap wrap" style="margin-top:8px">
        <label class="inline">Status <select id="gf-st">${[["", "all"], ["available", "free now"], ["dropping", "dropping soon"], ["for sale", "closeouts"], ["auction", "auctions"], ["taken", "taken"]].map(([k, l]) => `<option value="${k}" ${g.st === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="inline">Service <select id="gf-cat"><option value="">all</option>${cats.map((c) => `<option ${c === g.cat ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
        <label class="inline">Place <select id="gf-kind"><option value="">all</option>${r.kinds.map((k) => `<option ${k === g.kind ? "selected" : ""}>${k}</option>`).join("")}</select></label>
        <label class="inline">Country <select id="gf-cc"><option value="">all</option>${ccs.map((c) => `<option ${c === g.cc ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
        <label class="inline">Geo value at least <input id="gf-geo" type="number" min="0" max="100" value="${g.mingeo}" style="width:60px"></label>
        <label class="inline">Score at least <input id="gf-min" type="number" min="0" max="100" value="${g.min}" style="width:60px"></label>
        <label class="inline">Contains <input id="gf-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(g.q)}" style="width:110px"></label>
        <label class="inline">Sort <select id="gf-sort">${[["geo", "geo value"], ["score", "score"], ["pop", "biggest place"], ["price", "lowest price"]].map(([k, l]) => `<option value="${k}" ${g.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="inline" title="Places that are also everyday words (Nice, Mobile), villages and short town names that are mostly word fragments"><input type="checkbox" id="gf-weak" ${g.weak ? "checked" : ""}> Show doubtful places</label>
        <button class="btn sm" id="gf-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:62vh"><table data-sk="geo"><thead><tr><th>Domain</th><th>Geo</th><th>Score</th><th>Place</th><th>Service</th><th>Where</th><th>Status</th><th>Drop / ends</th><th>TLDs</th></tr></thead><tbody>
      ${shown.slice(0, lim_geo).map((x) => `<tr><td><b>${domainName(x.domain, x.link)}</b></td><td>${geoBadge(x.geo)}</td><td style="white-space:nowrap">${scoreBadge(x.score, x.domain)}${bonusTag(x)}</td>
        <td>${esc(x.place)} <span class="muted" style="font-size:12px">${esc(x.place_kind)} ${esc(x.cc)} ${geoPop(x.pop)}${x.common ? " · common word" : ""}${x.doubtful ? " · doubtful" : ""}</span></td>
        <td>${esc(x.service)} <span class="muted" style="font-size:12px">${esc(x.category)}</span></td><td class="muted" style="font-size:12px">${where(x)}</td>
        <td>${esc(GEO_ST[x.status] || x.status)}</td><td class="muted" style="font-size:12px">${esc(String(x.drop || x.ends || "").slice(0, 16).replace("T", " "))}</td>${x.tlds !== undefined ? tldCell(x) : "<td></td>"}</tr>`).join("")
      || `<tr><td colspan="9" class="muted">${rows.length ? "Nothing here at this filter." : "Scan the lists to see names."}</td></tr>`}${moreRow("geo", shown.length, 2000, 9)}</tbody></table></div>
      ${shown.length > 2000 ? `<p class="muted">Showing the first 2,000 of ${shown.length.toLocaleString()}.</p>` : ""}</div>
      <div class="card"><div class="row between"><h3 style="margin:0">Daily scan</h3><label class="inline">Scan every day ${toggle("geo-on", cfg.enabled)}</label></div>
      <div class="form"><label>Scan daily at (UTC hour)<input id="geo-hour" type="number" min="0" max="23" value="${cfg.hour_utc}"></label>
        <label>Ask the registry about the best (drop lists)<input id="geo-check" type="number" min="0" max="2000" value="${cfg.check_top}"></label>
        <label>Keep at most<input id="geo-keep" type="number" min="100" max="20000" value="${cfg.keep}"></label></div>
      <div class="row gap" style="margin-top:8px"><button class="btn" id="geo-save">Save</button></div></div>`;
    const re = () => PAGE.geo.find();
    const bind = (id, k, f2 = (v) => v) => ($(id).onchange = (e) => { g[k] = f2(e.target.type === "checkbox" ? e.target.checked : e.target.value); re(); });
    bind("#gf-st", "st"); bind("#gf-cat", "cat"); bind("#gf-kind", "kind"); bind("#gf-cc", "cc"); bind("#gf-geo", "mingeo", Number); bind("#gf-min", "min", Number);
    bind("#gf-q", "q", (v) => v.trim().toLowerCase()); bind("#gf-sort", "sort"); bind("#gf-weak", "weak");
    $$("[data-gsrc]").forEach((c) => (c.onchange = run(async () => { r.config = await api("/api/geo", { method: "PUT", body: { sources: { [c.dataset.gsrc]: c.checked } } }); })));
    $("#geo-scan").onclick = run(async () => { await api("/api/geo/find", { method: "POST" }); toast("Scanning today's lists…"); setTimeout(() => PAGE.geo.load(), 800); });
    $("#gf-csv").onclick = () => geoCsv(shown, ["domain", "geo", "score", "place", "place_kind", "cc", "pop", "service", "category", "kind", "source", "price", "status", "drop", "ends", "link"], "city-service-names.csv");
    const save = async () => { r.config = await api("/api/geo", { method: "PUT", body: { enabled: $("#geo-on").classList.contains("on"), hour_utc: +$("#geo-hour").value, check_top: +$("#geo-check").value, keep: +$("#geo-keep").value } }); };
    $("#geo-on").onclick = run(async (e) => { e.target.classList.toggle("on"); try { await save(); } catch (err) { e.target.classList.toggle("on"); throw err; } toast(e.target.classList.contains("on") ? `Daily scan on, at ${$("#geo-hour").value}:00 UTC` : "Daily scan off"); });
    $("#geo-save").onclick = run(async () => { await save(); toast("Saved"); });
    bindScoreBadges();
  },
  paste() {
    const g = S.geo, r = g.data, p = r.state.paste || {}, rows = p.rows || [];
    const when = (t) => (t ? new Date(t).toLocaleString() : "");
    let shown = rows.filter((x) => (g.pall || x.place) && (g.weak || (!x.common && !x.doubtful)) && (!g.pst || x.status === g.pst) && (!g.q || x.domain.includes(g.q)));
    shown = colSort("gpaste", shown);
    const status = p.running ? `<b>Working…</b> ${esc(p.progress || "")}` : p.finished ? (p.ok ? `Checked ${when(p.finished)}: <b>${(p.total || 0).toLocaleString()}</b> names, <b>${(p.found || 0).toLocaleString()}</b> city + service.`
      : `<span class="err">Failed ${when(p.finished)}: ${esc(p.message)}</span>`) : `<span class="muted">Paste names and press Evaluate.</span>`;
    const lim_gpaste = lim("gpaste", JSON.stringify([g.pall, g.weak, g.pst, g.q, CSORT.gpaste]), 2000, () => PAGE.geo.paste());
    $("#geo-body").html = `<div class="card"><h3 style="margin-top:0">Paste a list to evaluate</h3>
      <p class="muted" style="margin:4px 0">Any list: expiring names from another site, a backorder list, a CSV export. One name a line, or the first column of a CSV. A name without an extension is read as .com. City + service names get a geo value and the best ${r.config.check_top} are checked at the registry; the rest get their general score.</p>
      <textarea id="gp-text" rows="8" style="width:100%" placeholder="KuwaitDiving.com&#10;caymancarrental.com&#10;Mallorca photographer.com">${esc(g.ptext || "")}</textarea>
      <div class="row gap wrap" style="margin-top:8px"><button class="btn primary" id="gp-run" ${p.running ? "disabled" : ""}>Evaluate</button>
        <label class="btn sm ghost" style="cursor:pointer">Load a file<input type="file" id="gp-file" accept=".csv,.txt" hidden></label>
        <label class="inline"><input type="checkbox" id="gp-check" checked> Check free / dropping at the registry</label></div>
      <p style="margin:8px 0 0">${status}</p></div>
      <div class="card"><div class="row gap wrap">
        <label class="inline"><input type="checkbox" id="gp-all" ${g.pall ? "checked" : ""}> Show names with no city + service too</label>
        <label class="inline" title="Places that are also everyday words, villages and short town names"><input type="checkbox" id="gp-weak" ${g.weak ? "checked" : ""}> Show doubtful places</label>
        <label class="inline">Status <select id="gp-st">${[["", "all"], ["available", "free now"], ["expired", "expired"], ["redemption", "redemption"], ["pending_delete", "pending delete"], ["taken", "taken"], ["not checked", "not checked"]].map(([k, l]) => `<option value="${k}" ${g.pst === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="inline">Contains <input id="gp-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(g.q)}" style="width:110px"></label>
        <span class="muted">${shown.length.toLocaleString()} shown</span><button class="btn sm" id="gp-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:60vh"><table data-sk="gpaste"><thead><tr><th>Domain</th><th>Geo</th><th>Score</th><th>Place</th><th>Service</th><th>Status</th><th>Drop</th></tr></thead><tbody>
      ${shown.slice(0, lim_gpaste).map((x) => `<tr><td><b>${domainName(x.domain)}</b></td><td>${x.place ? geoBadge(x.geo) : '<span class="muted">–</span>'}</td><td>${scoreBadge(x.score, x.domain)}</td>
        <td>${x.place ? `${esc(x.place)} <span class="muted" style="font-size:12px">${esc(x.place_kind)} ${esc(x.cc)} ${geoPop(x.pop)}${x.common ? " · common word" : ""}${x.doubtful ? " · doubtful" : ""}</span>` : '<span class="muted">no city + service</span>'}</td>
        <td>${x.service ? `${esc(x.service)} <span class="muted" style="font-size:12px">${esc(x.category)}</span>` : ""}</td><td>${esc(GEO_ST[x.status] || x.status)}</td>
        <td class="muted" style="font-size:12px">${esc(String(x.drop || "").slice(0, 16).replace("T", " "))}</td></tr>`).join("")
      || `<tr><td colspan="7" class="muted">${rows.length ? "Nothing here at this filter." : "No list evaluated yet."}</td></tr>`}${moreRow("gpaste", shown.length, 2000, 7)}</tbody></table></div>
      ${shown.length > 2000 ? `<p class="muted">Showing the first 2,000 of ${shown.length.toLocaleString()}: export CSV for all.</p>` : ""}</div>`;
    const re = () => PAGE.geo.paste();
    const go = async (text) => { const res = await api("/api/geo/paste", { method: "POST", body: { text, check: $("#gp-check").checked } }); toast(`Evaluating ${res.names.toLocaleString()} names…`); setTimeout(() => PAGE.geo.load(), 800); };
    $("#gp-text").oninput = (e) => { g.ptext = e.target.value; };
    $("#gp-run").onclick = run(async () => { await go($("#gp-text").value); });
    $("#gp-file").onchange = run(async (e) => { const f = e.target.files[0]; if (f) await go(await f.text()); });
    $("#gp-all").onchange = (e) => { g.pall = e.target.checked; re(); };
    $("#gp-weak").onchange = (e) => { g.weak = e.target.checked; re(); };
    $("#gp-st").onchange = (e) => { g.pst = e.target.value; re(); };
    $("#gp-q").onchange = (e) => { g.q = e.target.value.trim().toLowerCase(); re(); };
    $("#gp-csv").onclick = () => geoCsv(shown, ["domain", "geo", "score", "place", "place_kind", "cc", "pop", "service", "category", "status", "drop"], "pasted-list.csv");
    bindScoreBadges();
  },
  async lists() {
    const g = S.geo, r = g.data, L = r.lists;
    const qs = new URLSearchParams({ q: g.pq, kind: g.pkind, cc: g.pcc, min_pop: g.pmin || 0, limit: 200, offset: g.poff,
      ...(g.pshow === "on" ? { enabled: "1" } : g.pshow === "off" ? { enabled: "0" } : g.pshow === "common" ? { common: "1" } : g.pshow === "custom" ? { custom: "true" } : {}) });
    const [pl, sv] = await Promise.all([api("/api/geo/places?" + qs), api("/api/geo/services?" + new URLSearchParams({ q: g.sq, category: g.scat }))]);
    const cats = [...new Set([...r.categories, ...sv.rows.map((x) => x.category)])];
    $("#geo-body").html = `<div class="card"><div class="row between"><h3 style="margin:0">Places <span class="muted" style="font-weight:normal">${L.places.toLocaleString()} on · ${L.places_off} off · ${L.places_custom} yours · ${L.places_common.toLocaleString()} marked common word</span></h3>
        <button class="btn sm ghost" id="gl-restore" title="Add back built-in entries you deleted and switch every built-in entry on again. Your own entries stay.">Restore built-in lists</button></div>
      <p class="muted" style="margin:4px 0">${Object.entries(L.kinds).map(([k, n]) => `${esc(k)} ${n.toLocaleString()}`).join(" · ")}. Built in: every place GeoNames lists with 500+ people, US counties, countries, US states, and islands, regions and resort towns.</p>
      <div class="row gap wrap"><input id="gl-q" placeholder="search" value="${esc(g.pq)}" style="width:140px">
        <select id="gl-kind"><option value="">any kind</option>${r.kinds.map((k) => `<option ${k === g.pkind ? "selected" : ""}>${k}</option>`).join("")}</select>
        <select id="gl-cc"><option value="">any country</option>${L.countries.map((c) => `<option ${c === g.pcc ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        <input id="gl-min" type="number" min="0" placeholder="min people" value="${g.pmin || ""}" style="width:100px">
        <select id="gl-show">${[["", "all"], ["on", "on"], ["off", "switched off"], ["common", "marked common word"], ["custom", "added by you"]].map(([k, l]) => `<option value="${k}" ${g.pshow === k ? "selected" : ""}>${l}</option>`).join("")}</select>
        <span class="muted">${pl.total.toLocaleString()} match</span>
        <button class="btn sm" id="gl-prev" ${g.poff ? "" : "disabled"}>‹</button><button class="btn sm" id="gl-next" ${g.poff + 200 < pl.total ? "" : "disabled"}>›</button></div>
      <div class="table-wrap" style="max-height:46vh"><table><thead><tr><th>Place</th><th>Kind</th><th>Country</th><th>People</th><th>Region</th><th title="Also an everyday word: matches are hidden unless you show doubtful places">Common word</th><th>On</th><th></th></tr></thead><tbody>
      ${pl.rows.map((x) => `<tr><td><b>${esc(x.name)}</b>${x.custom ? ' <span class="pill">yours</span>' : ""}</td><td>${esc(x.kind)}</td><td>${esc(x.cc)}</td><td class="mono">${x.pop ? x.pop.toLocaleString() : ""}</td><td class="muted">${esc(x.region)}</td>
        <td><input type="checkbox" data-pcommon="${esc(x.name)}" ${x.common ? "checked" : ""}></td><td><input type="checkbox" data-pon="${esc(x.name)}" ${x.enabled ? "checked" : ""}></td>
        <td><button class="btn sm ghost" data-pdel="${esc(x.name)}" title="${x.custom ? "Delete" : "Switch off (built-in)"}">✕</button></td></tr>`).join("") || '<tr><td colspan="8" class="muted">No places at this filter.</td></tr>'}</tbody></table></div>
      <div class="row gap wrap" style="margin-top:10px;align-items:flex-start"><textarea id="gl-add" rows="3" style="flex:1;min-width:260px" placeholder="Add places, one a line: name, kind, country code, people&#10;Mallorca, destination, ES&#10;Grand Cayman"></textarea>
        <div class="stack" style="gap:6px"><select id="gl-addkind">${r.kinds.map((k) => `<option ${k === "destination" ? "selected" : ""}>${k}</option>`).join("")}</select><input id="gl-addcc" placeholder="country code" style="width:110px">
        <button class="btn" id="gl-addbtn">Add places</button><label class="btn sm ghost" style="cursor:pointer">Import CSV<input type="file" id="gl-file" accept=".csv,.txt" hidden></label></div></div></div>
      <div class="card"><h3 style="margin-top:0">Service words <span class="muted" style="font-weight:normal">${L.services} on · ${L.services_off} off · ${L.services_custom} yours</span></h3>
      <p class="muted" style="margin:4px 0">The last word of a service phrase: "diving" matches scuba diving, "rental" matches car rental, "chef" matches private chef. Add a whole phrase (pest control) when its last word alone is too broad.</p>
      <div class="row gap wrap"><input id="gs-q" placeholder="search" value="${esc(g.sq)}" style="width:140px"><select id="gs-cat"><option value="">all categories</option>${cats.map((c) => `<option ${c === g.scat ? "selected" : ""}>${esc(c)}</option>`).join("")}</select><span class="muted">${sv.rows.length} words</span></div>
      <div style="max-height:40vh;overflow:auto;margin-top:8px">${cats.filter((c) => sv.rows.some((x) => x.category === c)).map((c) => `<div style="margin:6px 0"><b>${esc(c)}</b><div class="row gap wrap" style="margin-top:4px">
        ${sv.rows.filter((x) => x.category === c).map((x) => `<span class="pill" style="opacity:${x.enabled ? 1 : 0.45}"><label style="cursor:pointer"><input type="checkbox" data-son="${esc(x.word)}" ${x.enabled ? "checked" : ""}> ${esc(x.word)}</label>${x.custom ? ` <a data-sdel="${esc(x.word)}" title="Delete" style="cursor:pointer">✕</a>` : ""}</span>`).join("")}</div></div>`).join("")}</div>
      <div class="row gap wrap" style="margin-top:10px;align-items:flex-start"><textarea id="gs-add" rows="3" style="flex:1;min-width:260px" placeholder="Add services, one a line (a category after a comma is optional)&#10;ghost tours, Travel &amp; activities&#10;notary"></textarea>
        <div class="stack" style="gap:6px"><select id="gs-addcat">${cats.map((c) => `<option>${esc(c)}</option>`).join("")}</select><button class="btn" id="gs-addbtn">Add services</button></div></div></div>`;
    const re = () => PAGE.geo.lists();
    const refresh = async () => { g.data.lists = (await api("/api/geo")).lists; re(); };
    $("#gl-q").onchange = (e) => { g.pq = e.target.value.trim(); g.poff = 0; re(); };
    $("#gl-kind").onchange = (e) => { g.pkind = e.target.value; g.poff = 0; re(); };
    $("#gl-cc").onchange = (e) => { g.pcc = e.target.value; g.poff = 0; re(); };
    $("#gl-min").onchange = (e) => { g.pmin = +e.target.value || 0; g.poff = 0; re(); };
    $("#gl-show").onchange = (e) => { g.pshow = e.target.value; g.poff = 0; re(); };
    $("#gl-prev").onclick = () => { g.poff = Math.max(0, g.poff - 200); re(); };
    $("#gl-next").onclick = () => { g.poff += 200; re(); };
    $$("[data-pon]").forEach((c) => (c.onchange = run(async () => { await api("/api/geo/places/" + encodeURIComponent(c.dataset.pon), { method: "PATCH", body: { enabled: c.checked } }); })));
    $$("[data-pcommon]").forEach((c) => (c.onchange = run(async () => { await api("/api/geo/places/" + encodeURIComponent(c.dataset.pcommon), { method: "PATCH", body: { common: c.checked } }); })));
    $$("[data-pdel]").forEach((b) => (b.onclick = run(async () => { const res = await api("/api/geo/places/" + encodeURIComponent(b.dataset.pdel), { method: "DELETE" }); toast(`${b.dataset.pdel}: ${res.result}`); await refresh(); })));
    const addPlaces = async (text) => { const res = await api("/api/geo/places", { method: "POST", body: { text, kind: $("#gl-addkind").value, cc: $("#gl-addcc").value } });
      toast(`${res.added} added, ${res.updated} updated${res.bad.length ? `, ${res.bad.length} skipped` : ""}`); await refresh(); };
    $("#gl-addbtn").onclick = run(async () => { await addPlaces($("#gl-add").value); });
    $("#gl-file").onchange = run(async (e) => { const f = e.target.files[0]; if (f) await addPlaces(await f.text()); });
    $("#gl-restore").onclick = run(async () => { const res = await api("/api/geo/restore", { method: "POST" }); toast(`Built-in lists restored (${res.places} places and ${res.services} services added back)`); await refresh(); });
    $("#gs-q").onchange = (e) => { g.sq = e.target.value.trim(); re(); };
    $("#gs-cat").onchange = (e) => { g.scat = e.target.value; re(); };
    $$("[data-son]").forEach((c) => (c.onchange = run(async () => { await api("/api/geo/services/" + encodeURIComponent(c.dataset.son), { method: "PATCH", body: { enabled: c.checked } }); c.closest(".pill").style.opacity = c.checked ? 1 : 0.45; })));
    $$("[data-sdel]").forEach((b) => (b.onclick = run(async () => { await api("/api/geo/services/" + encodeURIComponent(b.dataset.sdel), { method: "DELETE" }); await refresh(); })));
    $("#gs-addbtn").onclick = run(async () => { const res = await api("/api/geo/services", { method: "POST", body: { text: $("#gs-add").value, category: $("#gs-addcat").value } }); toast(`${res.added} services added`); await refresh(); });
  },
};

// ---------------------------------------------------------------- dictionary words
const wordBadge = (v) => `<b class="mono" style="color:${v >= 80 ? "var(--ok,#13915f)" : v >= 60 ? "inherit" : "var(--muted,#888)"}" title="Word value: one word over two, English, how common the words are, length, extension">${v ?? ""}</b>`;
const wordWhere = (x) => x.kind === "closeout" ? `${x.source === "dynadot" ? "Dynadot" : "GoDaddy"} closeout ${esc(cash(x.price))}` : x.kind === "auction" ? `GoDaddy auction ${esc(x.price ?? "")}${x.bids ? `, ${x.bids} bids` : ""}` : x.kind === "dropped" ? "dropped" : x.kind === "expiring" ? "expiring" : "pasted";
const wordCell = (x, langs) => `${esc(x.word)} <span class="muted" style="font-size:12px">${esc(langs[x.lang] || x.lang)} · ${esc(x.wkind)}${x.inflected ? " · plural/-ing/-ed form" : ""}</span>`;
const wordOk = (x, w) => (w.infl || !x.inflected) && (!w.lang || x.lang === w.lang) && (!w.wk || x.wkind === w.wk);
PAGE.words = {
  async render() {
    if (S.page !== "words") return; // left this page while it loaded
    $("#page").innerHTML = `<div class="stack"><div id="wd-stats"></div><div class="card"><div class="tabs">
      ${[["find", "Find in expired domains"], ["paste", "Paste a list"], ["lists", "Languages"]].map(([k, l]) => `<span class="tab ${S.wd.view === k ? "on" : ""}" data-wv="${k}">${l}</span>`).join("")}</div>
      <p class="muted" style="margin:6px 0 0">Expired domains that are <b>one real word</b> (Harbor.com, Lantern.net) or <b>two real words joined</b> (BlueFox.com, SmartLane.com), in English or Spanish, French, German, Italian, Portuguese and Dutch, found in the lists the app checks (daily drops, GoDaddy and Dynadot closeouts, GoDaddy's expired auctions) or in a list you paste. Plurals, -ing and past (-ed) forms are hidden unless you show them. Ranked by <b>word value</b> (one word over two, English, how common the words are, length, extension).</p>
      <div id="wd-body"></div></div>`;
    $$("[data-wv]").forEach((t) => (t.onclick = () => { S.wd.view = t.dataset.wv; saveFilters(); PAGE.words.render(); }));
    if (CACHE.words) PAGE.words.load(CACHE.words).catch(() => {}); // last data first, so the page is instant
    await PAGE.words.load();
  },
  async load(cached) {
    if (!$("#wd-body")) return;
    const r = cached || (CACHE.words = await api("/api/words?rows=true"));
    S.wd.data = r;
    const f = r.state.find || {}, rows = f.rows || [], w = S.wd;
    const base = rows.filter((x) => w.infl || !x.inflected);
    $("#wd-stats").html = stats([["Found in today's lists", base.length, "ok"], ["One word", base.filter((x) => x.wkind === "one word").length],
      ["Two words", base.filter((x) => x.wkind === "two words").length], ["Free now", base.filter((x) => x.status === "available").length],
      ["Dropping soon", base.filter((x) => ["expired", "redemption", "pending_delete"].includes(x.status)).length]]);
    (({ find: PAGE.words.find, paste: PAGE.words.paste, lists: PAGE.words.lists })[w.view] || PAGE.words.find)();
    clearTimeout(S.wdTimer);
    if (r.state.find.running || (r.state.paste || {}).running) S.wdTimer = setTimeout(() => S.page === "words" && PAGE.words.load(), 2500);
  },
  filters(w, r, rows, idp) {
    const langs = [...new Set(rows.map((x) => x.lang))];
    return `<label class="inline">Language <select id="${idp}-lang"><option value="">all</option>${langs.map((k) => `<option value="${k}" ${w.lang === k ? "selected" : ""}>${esc(r.langs[k] || k)}</option>`).join("")}</select></label>
      <label class="inline">Words <select id="${idp}-wk">${[["", "one or two"], ["one word", "one word"], ["two words", "two words"]].map(([k, l]) => `<option value="${k}" ${w.wk === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      <label class="inline" title="gardens, wedding (wed), baked (bake): word forms rather than dictionary entries"><input type="checkbox" id="${idp}-infl" ${w.infl ? "checked" : ""}> Show plurals, -ing and -ed forms</label>`;
  },
  bindFilters(w, idp, re) {
    $(`#${idp}-lang`).onchange = (e) => { w.lang = e.target.value; re(); };
    $(`#${idp}-wk`).onchange = (e) => { w.wk = e.target.value; re(); };
    $(`#${idp}-infl`).onchange = (e) => { w.infl = e.target.checked; PAGE.words.load(S.wd.data); };
  },
  find() {
    const w = S.wd, r = w.data, f = r.state.find || {}, rows = f.rows || [], cfg = r.config;
    const when = (t) => (t ? new Date(t).toLocaleString() : "");
    let shown = rows.filter((x) => wordOk(x, w) && x.score >= w.min && (x.wv ?? 0) >= w.minwv && (!w.q || x.domain.includes(w.q))
      && (!w.st || (w.st === "dropping" ? ["expired", "redemption", "pending_delete"].includes(x.status) : x.status === w.st)));
    if (w.sort === "score") shown = [...shown].sort((a, b) => b.score - a.score);
    if (w.sort === "price") shown = [...shown].sort((a, b) => (money(a.price) ?? 1e9) - (money(b.price) ?? 1e9));
    if (w.sort === "short") shown = [...shown].sort((a, b) => a.domain.length - b.domain.length || b.wv - a.wv);
    shown = colSort("words", shown);
    const status = f.running ? `<b>Running now…</b> ${esc(f.progress || "")}` : f.finished ? (f.ok ? `Last scan ${when(f.finished)}: <b>${(f.total || 0).toLocaleString()}</b> names read, <b>${(f.found || 0).toLocaleString()}</b> dictionary-word names found.`
      : `<span class="err">Last scan ${when(f.finished)} failed: ${esc(f.message)}</span>`) : `<span class="muted">Not scanned yet: press Scan now.</span>`;
    const src = (f.sources || []).map((s) => `${esc(s.name)}: ${s.ok ? `${(s.found || 0).toLocaleString()} of ${(s.names || 0).toLocaleString()}` : `<span class="err">${esc(s.message)}</span>`}`).join(" · ");
    const lim_words = lim("words", JSON.stringify([w.min, w.minwv, w.q, w.st, w.sort, w.lang, w.wk, w.infl, CSORT.words]), 2000, () => PAGE.words.find());
    $("#wd-body").html = `<div class="card"><div class="row between"><h3 style="margin:0">Find in expired domains</h3><button class="btn primary" id="wd-scan" ${f.running ? "disabled" : ""}>Scan now</button></div>
      <p style="margin:6px 0">${status}</p>${src ? `<p class="muted" style="margin-top:0">${src}</p>` : ""}
      <div class="row gap wrap">${Object.entries(r.sources).map(([k, l]) => `<label class="inline"><input type="checkbox" data-wsrc="${k}" ${cfg.sources[k] ? "checked" : ""}> ${esc(l)}${k === "dynadot" && !r.dynadot_account ? ' <span class="muted">(add your Dynadot account first)</span>' : ""}</label>`).join("")}</div>
      <div class="row gap wrap" style="margin-top:8px">
        <label class="inline">Status <select id="wd-st">${[["", "all"], ["available", "free now"], ["dropping", "dropping soon"], ["for sale", "closeouts"], ["auction", "auctions"], ["taken", "taken"]].map(([k, l]) => `<option value="${k}" ${w.st === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        ${PAGE.words.filters(w, r, rows, "wd")}
        <label class="inline">Word value at least <input id="wd-wv" type="number" min="0" max="100" value="${w.minwv}" style="width:60px"></label>
        <label class="inline">Score at least <input id="wd-min" type="number" min="0" max="100" value="${w.min}" style="width:60px"></label>
        <label class="inline">Contains <input id="wd-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(w.q)}" style="width:110px"></label>
        <label class="inline">Sort <select id="wd-sort">${[["wv", "word value"], ["score", "score"], ["short", "shortest"], ["price", "lowest price"]].map(([k, l]) => `<option value="${k}" ${w.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <span class="muted">${shown.length.toLocaleString()} shown</span><button class="btn sm" id="wd-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:62vh"><table data-sk="words"><thead><tr><th>Domain</th><th>Word value</th><th>Score</th><th>Word</th><th>Where</th><th>Status</th><th>Drop / ends</th><th>TLDs</th></tr></thead><tbody>
      ${shown.slice(0, lim_words).map((x) => `<tr><td><b>${domainName(x.domain, x.link)}</b></td><td>${wordBadge(x.wv)}</td><td style="white-space:nowrap">${scoreBadge(x.score, x.domain)}${bonusTag(x)}</td>
        <td>${wordCell(x, r.langs)}</td><td class="muted" style="font-size:12px">${wordWhere(x)}</td>
        <td>${esc(GEO_ST[x.status] || x.status)}</td><td class="muted" style="font-size:12px">${esc(String(x.drop || x.ends || "").slice(0, 16).replace("T", " "))}</td>${x.tlds !== undefined ? tldCell(x) : "<td></td>"}</tr>`).join("")
      || `<tr><td colspan="8" class="muted">${rows.length ? "Nothing here at this filter." : "Scan the lists to see names."}</td></tr>`}${moreRow("words", shown.length, 2000, 8)}</tbody></table></div>
      ${shown.length > 2000 ? `<p class="muted">Showing the first 2,000 of ${shown.length.toLocaleString()}: export CSV for all.</p>` : ""}</div>
      <div class="card"><div class="row between"><h3 style="margin:0">Daily scan</h3><label class="inline">Scan every day ${toggle("wd-on", cfg.enabled)}</label></div>
      <div class="form"><label>Scan daily at (UTC hour)<input id="wd-hour" type="number" min="0" max="23" value="${cfg.hour_utc}"></label>
        <label>Ask the registry about the best (drop lists)<input id="wd-check" type="number" min="0" max="2000" value="${cfg.check_top}"></label>
        <label>Keep at most<input id="wd-keep" type="number" min="100" max="20000" value="${cfg.keep}"></label></div>
      <div class="row gap" style="margin-top:8px"><button class="btn" id="wd-save">Save</button></div></div>`;
    const re = () => PAGE.words.find();
    const bind = (id, k, f2 = (v) => v) => ($(id).onchange = (e) => { w[k] = f2(e.target.value); re(); });
    bind("#wd-st", "st"); bind("#wd-wv", "minwv", Number); bind("#wd-min", "min", Number); bind("#wd-q", "q", (v) => v.trim().toLowerCase()); bind("#wd-sort", "sort");
    PAGE.words.bindFilters(w, "wd", re);
    $$("[data-wsrc]").forEach((c) => (c.onchange = run(async () => { r.config = await api("/api/words", { method: "PUT", body: { sources: { [c.dataset.wsrc]: c.checked } } }); })));
    $("#wd-scan").onclick = run(async () => { await api("/api/words/find", { method: "POST" }); toast("Scanning today's lists…"); setTimeout(() => PAGE.words.load(), 800); });
    $("#wd-csv").onclick = () => geoCsv(shown, ["domain", "wv", "score", "word", "lang", "wkind", "inflected", "kind", "source", "price", "status", "drop", "ends", "link"], "dictionary-word-names.csv");
    const save = async () => { r.config = await api("/api/words", { method: "PUT", body: { enabled: $("#wd-on").classList.contains("on"), hour_utc: +$("#wd-hour").value, check_top: +$("#wd-check").value, keep: +$("#wd-keep").value } }); };
    $("#wd-on").onclick = run(async (e) => { e.target.classList.toggle("on"); try { await save(); } catch (err) { e.target.classList.toggle("on"); throw err; } toast(e.target.classList.contains("on") ? `Daily scan on, at ${$("#wd-hour").value}:00 UTC` : "Daily scan off"); });
    $("#wd-save").onclick = run(async () => { await save(); toast("Saved"); });
    bindScoreBadges();
  },
  paste() {
    const w = S.wd, r = w.data, p = r.state.paste || {}, rows = p.rows || [];
    const when = (t) => (t ? new Date(t).toLocaleString() : "");
    let shown = rows.filter((x) => (w.pall ? (!x.word || wordOk(x, w)) : x.word && wordOk(x, w)) && (!w.pst || x.status === w.pst) && (!w.q || x.domain.includes(w.q)));
    shown = colSort("wpaste", shown);
    const status = p.running ? `<b>Working…</b> ${esc(p.progress || "")}` : p.finished ? (p.ok ? `Checked ${when(p.finished)}: <b>${(p.total || 0).toLocaleString()}</b> names, <b>${(p.found || 0).toLocaleString()}</b> dictionary words.`
      : `<span class="err">Failed ${when(p.finished)}: ${esc(p.message)}</span>`) : `<span class="muted">Paste names and press Evaluate.</span>`;
    const lim_wpaste = lim("wpaste", JSON.stringify([w.pall, w.pst, w.q, w.lang, w.wk, w.infl, CSORT.wpaste]), 2000, () => PAGE.words.paste());
    $("#wd-body").html = `<div class="card"><h3 style="margin-top:0">Paste a list to evaluate</h3>
      <p class="muted" style="margin:4px 0">Any list: expiring names from another site, a backorder list, a CSV export. One name a line, or the first column of a CSV. A name without an extension is read as .com. Dictionary words get a word value and the best ${r.config.check_top} are checked at the registry; the rest get their score only.</p>
      <textarea id="wp-text" rows="8" style="width:100%" placeholder="harbor.com&#10;bluefox.com&#10;casabonita.com">${esc(w.ptext || "")}</textarea>
      <div class="row gap wrap" style="margin-top:8px"><button class="btn primary" id="wp-run" ${p.running ? "disabled" : ""}>Evaluate</button>
        <label class="btn sm ghost" style="cursor:pointer">Load a file<input type="file" id="wp-file" accept=".csv,.txt" hidden></label>
        <label class="inline"><input type="checkbox" id="wp-check" checked> Check free / dropping at the registry</label></div>
      <p style="margin:8px 0 0">${status}</p></div>
      <div class="card"><div class="row gap wrap">
        <label class="inline"><input type="checkbox" id="wp-all" ${w.pall ? "checked" : ""}> Show names that are not dictionary words too</label>
        ${PAGE.words.filters(w, r, rows.filter((x) => x.word), "wp")}
        <label class="inline">Status <select id="wp-st">${[["", "all"], ["available", "free now"], ["expired", "expired"], ["redemption", "redemption"], ["pending_delete", "pending delete"], ["taken", "taken"], ["not checked", "not checked"]].map(([k, l]) => `<option value="${k}" ${w.pst === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="inline">Contains <input id="wp-q" title="Filters as you type. Press / to jump here, Esc to leave." value="${esc(w.q)}" style="width:110px"></label>
        <span class="muted">${shown.length.toLocaleString()} shown</span><button class="btn sm" id="wp-csv">Export CSV</button></div>
      <div class="table-wrap" style="max-height:60vh"><table data-sk="wpaste"><thead><tr><th>Domain</th><th>Word value</th><th>Score</th><th>Word</th><th>Status</th><th>Drop</th></tr></thead><tbody>
      ${shown.slice(0, lim_wpaste).map((x) => `<tr><td><b>${domainName(x.domain)}</b></td><td>${x.word ? wordBadge(x.wv) : '<span class="muted">–</span>'}</td><td>${scoreBadge(x.score, x.domain)}</td>
        <td>${x.word ? wordCell(x, r.langs) : '<span class="muted">not a dictionary word</span>'}</td><td>${esc(GEO_ST[x.status] || x.status)}</td>
        <td class="muted" style="font-size:12px">${esc(String(x.drop || "").slice(0, 16).replace("T", " "))}</td></tr>`).join("")
      || `<tr><td colspan="6" class="muted">${rows.length ? "Nothing here at this filter." : "No list evaluated yet."}</td></tr>`}${moreRow("wpaste", shown.length, 2000, 6)}</tbody></table></div>
      ${shown.length > 2000 ? `<p class="muted">Showing the first 2,000 of ${shown.length.toLocaleString()}: export CSV for all.</p>` : ""}</div>`;
    const re = () => PAGE.words.paste();
    const send = async (text) => { const res = await api("/api/words/paste", { method: "POST", body: { text, check: $("#wp-check").checked } }); toast(`Evaluating ${res.names.toLocaleString()} names…`); setTimeout(() => PAGE.words.load(), 800); };
    $("#wp-text").oninput = (e) => { w.ptext = e.target.value; };
    $("#wp-run").onclick = run(async () => { await send($("#wp-text").value); });
    $("#wp-file").onchange = run(async (e) => { const f = e.target.files[0]; if (f) await send(await f.text()); });
    $("#wp-all").onchange = (e) => { w.pall = e.target.checked; re(); };
    $("#wp-st").onchange = (e) => { w.pst = e.target.value; re(); };
    $("#wp-q").onchange = (e) => { w.q = e.target.value.trim().toLowerCase(); re(); };
    PAGE.words.bindFilters(w, "wp", re);
    $("#wp-csv").onclick = () => geoCsv(shown, ["domain", "wv", "score", "word", "lang", "wkind", "inflected", "status", "drop"], "pasted-words.csv");
    bindScoreBadges();
  },
  lists() {
    const r = S.wd.data, cfg = r.config, L = r.lists.languages;
    $("#wd-body").html = `<div class="card"><h3 style="margin-top:0">Languages</h3>
      <p class="muted" style="margin:4px 0 10px">English words are dictionary entries (WordNet, base forms). The other languages use common words from the bundled word-frequency lists (Zipf 3+), without words that are also English; those are frequency lists, not dictionaries, so a few names and loan words get through. The next scan uses these settings.</p>
      <table><thead><tr><th>Use</th><th>Language</th><th>Words</th><th>Base forms</th></tr></thead><tbody>
      ${Object.entries(L).map(([k, x]) => `<tr><td><input type="checkbox" data-wlang="${k}" ${cfg.langs[k] ? "checked" : ""}></td><td>${esc(x.name)}</td><td class="mono">${x.words.toLocaleString()}</td><td class="mono">${x.base.toLocaleString()}</td></tr>`).join("")}</tbody></table>
      <label class="inline" style="margin-top:12px"><input type="checkbox" id="wl-two" ${cfg.two_words ? "checked" : ""}> Also find two words joined (BlueFox, SmartLane): both words common and from the same language</label></div>`;
    $$("[data-wlang]").forEach((c) => (c.onchange = run(async () => {
      try { r.config = await api("/api/words", { method: "PUT", body: { langs: { [c.dataset.wlang]: c.checked } } }); } catch (e) { c.checked = !c.checked; throw e; }
      toast(`${L[c.dataset.wlang].name} ${c.checked ? "on" : "off"}`);
    })));
    $("#wl-two").onchange = run(async (e) => { r.config = await api("/api/words", { method: "PUT", body: { two_words: e.target.checked } }); toast(e.target.checked ? "Two-word names on" : "Two-word names off"); });
  },
};

// ---------------------------------------------------------------- scoring rules (the parameter database)
PAGE.rules = {
  async render() {
    const cat = await api("/api/score/factors");
    const cats = [...new Set(cat.factors.map((f) => f.category))];
    const kinds = { auto: "From the name", lookup: "Free registry lookup", import: "Imported number", manual: "Your own check" };
    const cur = S.rulesCat;
    const shown = cat.factors.filter((f) => !cur || f.category === cur);
    const count = (k) => cat.factors.filter((f) => f.kind === k).length;
    if (S.page !== "rules") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="card"><div class="row between"><div><h3 style="margin-bottom:4px">${cat.factors.length} parameters domain investors use</h3>
        <div class="muted">Each one adds or removes points. <b>Weight</b> multiplies its points (0 turns it off, 2 doubles it). Your weights are saved in your database and used everywhere: scoring, watches and the auto-register gate. Sources are listed in docs/domain-scoring.md.</div></div>
        <button class="btn danger" id="ru-reset">Reset all to defaults</button></div>
        <div class="stats" style="margin-top:10px">${Object.entries(kinds).map(([k, v]) => `<div class="stat"><div class="k">${v}</div><div class="v">${count(k)}</div></div>`).join("")}</div>
        <p class="muted" style="margin-bottom:0">The name score weighs words &amp; meaning 47%, extension 27%, length 13% and brandability 13%, and a weak extension scales down everything else. Market signals (deep check or imported data) then add up to 25, and risks subtract. A famous trademark caps the score at 10.</p>
      </div>
      <div class="card"><div class="tabs"><span class="tab ${cur ? "" : "on"}" data-cat="">All</span>${cats.map((c) => `<span class="tab ${c === cur ? "on" : ""}" data-cat="${esc(c)}">${esc(c)}</span>`).join("")}</div>
        <div class="table-wrap" style="max-height:66vh"><table><thead><tr><th>On</th><th>Parameter</th><th>How it's measured</th><th>Points</th><th>Weight</th><th>Source</th></tr></thead><tbody>
        ${shown.map((f) => `<tr class="${f.enabled ? "" : "off-row"}"><td>${f.scored ? `<input type="checkbox" data-en="${f.id}" ${f.enabled ? "checked" : ""}>` : ""}</td>
          <td><b>${esc(f.name)}</b><div class="muted" style="font-size:11px">${esc(f.category)} · ${esc(kinds[f.kind])}</div></td>
          <td class="muted" style="font-size:12px;max-width:420px">${esc(f.description)}</td><td class="mono" style="white-space:nowrap">${esc(f.points)}</td>
          <td>${f.scored ? `<input type="number" step="0.25" min="0" max="5" value="${f.weight}" data-w="${f.id}" style="width:72px">` : `<span class="muted">checklist</span>`}</td><td class="mono muted">${esc(f.source)}</td></tr>`).join("")}
        </tbody></table></div></div>
    </div>`;
    $$("[data-cat]").forEach((t) => (t.onclick = () => { S.rulesCat = t.dataset.cat; PAGE.rules.render(); }));
    $$("[data-w]").forEach((i) => (i.onchange = run(async () => { await api(`/api/score/factors/${i.dataset.w}`, { method: "PUT", body: { weight: +i.value } }); toast("Weight saved"); })));
    $$("[data-en]").forEach((i) => (i.onchange = run(async () => { await api(`/api/score/factors/${i.dataset.en}`, { method: "PUT", body: { enabled: i.checked } }); i.closest("tr").classList.toggle("off-row", !i.checked); })));
    $("#ru-reset").onclick = run(async () => { if (!confirm("Reset every weight to its default?")) return; await api("/api/score/factors/reset", { method: "POST" }); PAGE.rules.render(); toast("Defaults restored"); });
  },
};

// ---------------------------------------------------------------- price alerts
PAGE.prices = {
  every: 5000,
  async render() {
    const sources = await api("/api/price-sources");
    if (S.page !== "prices") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="switch"><div><b>Price alert service</b><div class="muted">Every price change is emailed, up or down. Your threshold only decides which moves are flagged as an ALERT.</div></div>${toggle("sw-price", S.summary.switches?.price_enabled)}</div>
      <div id="p-stats"></div>
      <div class="card"><h3>Watch listings</h3>
        <div class="grid g2">
          <label>Domains<textarea id="p-domains" placeholder="brandname.com&#10;another.io"></textarea></label>
          <div class="form">
            <label>Source<select id="p-src">${sources.map((s) => `<option value="${s.key}">${esc(s.label)}</option>`).join("")}</select></label>
            <label>Check every (min, ≥5)<input id="p-every" type="number" min="5" value="60"></label>
            <label>Flag alert at (%)<input id="p-thr" type="number" step="0.5" value="10"></label>
            <label>Flag on<select id="p-dir"><option value="both">Either way</option><option value="down">Drops only</option><option value="up">Rises only</option></select></label>
            <button class="btn primary" id="p-add">Watch</button>
          </div>
        </div>
      </div>
      <div class="card" id="p-alerts"></div>
      <div class="card"><div id="p-filters"></div><div id="p-table"></div></div>
      <div class="card hidden" id="p-chart"></div>
    </div>`;
    $("#sw-price").onclick = run(async (e) => {
      const on = !e.target.classList.contains("on");
      await api("/api/settings", { method: "PUT", body: { price_enabled: on } }); e.target.classList.toggle("on", on); refreshSummary();
    });
    $("#p-add").onclick = run(async () => {
      const r = await api("/api/prices", { method: "POST", body: { domains: $("#p-domains").value, source: $("#p-src").value, every_min: +$("#p-every").value, threshold_pct: +$("#p-thr").value, direction: $("#p-dir").value } });
      $("#p-domains").value = ""; toast(`Watching ${r.added} listing(s)`); PAGE.prices.poll();
    });
    PAGE.prices.poll();
  },
  async poll() {
    if (!$("#p-table")) return;
    const [rows, alerts] = await Promise.all([api("/api/prices"), api("/api/alerts")]);
    const c = (s) => rows.filter((r) => r.status === s).length;
    const fmt = (v, cur) => (v == null ? "—" : `${Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 })} ${esc(cur || "")}`);
    const chg = (r) => (r.price != null && r.prev_price ? ((r.price - r.prev_price) / r.prev_price) * 100 : null);
    $("#p-stats").html = stats([["Watching", rows.length], ["Alerts", c("alert"), "bad"], ["Rising", c("rising")], ["Falling", c("falling")], ["Errors", c("error"), "warn"]]);
    $("#p-alerts").html = `<h3>Recent alerts</h3>${alerts.length ? `<table><tbody>${alerts.slice(0, 8).map((a) => `<tr><td><b>${domainName(a.domain)}</b></td><td class="muted">${esc(a.source)}</td><td>${ago(a.at)}</td><td class="mono">${fmt(a.prev_price)} → ${fmt(a.price)}</td><td class="mono" style="color:${a.change_pct < 0 ? "var(--bad)" : "var(--ok)"}">${a.change_pct > 0 ? "+" : ""}${a.change_pct.toFixed(1)}%</td></tr>`).join("")}</tbody></table>` : `<p class="muted">No threshold breaches yet.</p>`}`;
    $("#p-filters").html = filters(["alert", "rising", "falling", "stable", "queued", "unlisted", "error"], S.priceFilter, "pf");
    $$("[data-pf]").forEach((t) => (t.onclick = () => { S.priceFilter = t.dataset.pf; PAGE.prices.poll(); }));
    const shown = rows.filter((r) => !S.priceFilter || r.status === S.priceFilter);
    $("#p-table").html = `<div class="table-wrap"><table><thead><tr><th>Domain</th><th>Source</th><th>Status</th><th>Price</th><th>Previous</th><th>Change</th><th>Alert at</th><th>Every</th><th>Last checked</th><th>Trend</th><th></th></tr></thead><tbody>
      ${shown.map((r) => { const ch = chg(r); return `<tr title="${esc(r.error || "")}"><td><b>${domainName(r.domain)}</b></td><td class="muted">${esc(r.source)}</td><td>${st(r.status)}</td><td class="mono">${fmt(r.price, r.currency)}</td><td class="mono">${fmt(r.prev_price, r.currency)}</td>
      <td class="mono" style="color:${ch == null ? "" : ch < 0 ? "var(--bad)" : ch > 0 ? "var(--ok)" : ""}">${ch == null ? "—" : (ch > 0 ? "+" : "") + ch.toFixed(1) + "%"}</td>
      <td>${r.direction === "up" ? "+" : r.direction === "down" ? "−" : "±"}${r.threshold_pct}%</td><td>${r.every_min} m</td><td>${ago(r.last_checked)}</td><td>${spark(r.trend)}</td>
      <td class="row gap"><button class="btn sm" data-ch="${r.id}">Chart</button><button class="btn sm" data-pc="${r.id}">Check</button><button class="btn sm danger" data-pd="${r.id}">×</button></td></tr>`; }).join("") || `<tr><td colspan="11" class="muted">No listings watched.</td></tr>`}
      </tbody></table></div>`;
    $$("[data-pc]").forEach((b) => (b.onclick = run(async () => { b.disabled = true; await api(`/api/prices/${b.dataset.pc}/check`, { method: "POST" }); PAGE.prices.poll(); })));
    $$("[data-pd]").forEach((b) => (b.onclick = run(async () => { await api(`/api/prices/${b.dataset.pd}`, { method: "DELETE" }); PAGE.prices.poll(); })));
    $$("[data-ch]").forEach((b) => (b.onclick = run(async () => {
      const h = await api(`/api/prices/${b.dataset.ch}/history`), r = rows.find((x) => x.id == b.dataset.ch);
      const box = $("#p-chart"); box.classList.remove("hidden");
      if (h.length < 2) { box.innerHTML = `<h3>${domainName(r.domain)}</h3><p class="muted">Not enough history yet.</p>`; return; }
      const W = 800, H = 220, P = 40, v = h.map((x) => x.price), mn = Math.min(...v), mx = Math.max(...v), rg = mx - mn || 1;
      const X = (i) => P + (i / (h.length - 1)) * (W - 2 * P), Y = (p) => H - P - ((p - mn) / rg) * (H - 2 * P);
      box.innerHTML = `<div class="row between"><h3>${domainName(r.domain)} · ${esc(r.source)}</h3><button class="btn sm" id="p-close">Close</button></div>
        <svg viewBox="0 0 ${W} ${H}" width="100%"><line x1="${P}" x2="${W - P}" y1="${H - P}" y2="${H - P}" stroke="var(--line)"/>
        <text x="4" y="${Y(mx) + 4}" font-size="11" fill="var(--muted)">${mx.toLocaleString()}</text><text x="4" y="${Y(mn) + 4}" font-size="11" fill="var(--muted)">${mn.toLocaleString()}</text>
        <polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${h.map((x, i) => `${X(i)},${Y(x.price)}`).join(" ")}"/>
        ${h.map((x, i) => `<circle cx="${X(i)}" cy="${Y(x.price)}" r="3" fill="var(--accent)"><title>${dt(x.at)}: ${x.price}</title></circle>`).join("")}
        <text x="${P}" y="${H - 12}" font-size="11" fill="var(--muted)">${dt(h[0].at)}</text><text x="${W - P}" y="${H - 12}" font-size="11" fill="var(--muted)" text-anchor="end">${dt(h.at(-1).at)}</text></svg>`;
      $("#p-close").onclick = () => box.classList.add("hidden");
      box.scrollIntoView({ behavior: "smooth" });
    })));
  },
};

// ---------------------------------------------------------------- availability checker
PAGE.check = {
  STAGES: {
    active: "Registered and in use. The owner can renew it any time.",
    grace: "Expired, but the owner can still renew at the normal price (about 0–45 days, depends on the registrar).",
    redemption: "Deleted by the registrar. Only the old owner can restore it, for a fee (about 30 days).",
    pending_delete: "Locked for deletion. No one can renew it. It drops to the public in about 5 days.",
    available: "Not registered. Anyone can register it now.",
  },
  VERDICT: { available: "Available", active: "Taken", grace: "Expired (grace)", redemption: "Redemption", pending_delete: "Pending delete", error: "Lookup failed", unknown: "Unknown" },
  async render() {
    if (S.page !== "check") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div id="c-stats"></div>
      <div class="card"><div class="row gap"><input id="c-domain" placeholder="example.com" style="flex:1;min-width:240px"><button class="btn primary" id="c-go">Look up</button></div>
        <p class="muted" style="margin:8px 0 0">Asks the registry over RDAP first and falls back to WHOIS. A failed lookup is shown as failed, never as available.</p></div>
      <div id="c-out"></div>
      <div class="card"><div class="row between"><h3>Lookup history</h3><button class="btn sm ghost" id="c-clear">Clear history</button></div><div id="c-hist"></div></div>
    </div>`;
    const lookup = run(async (_e, d = $("#c-domain").value.trim()) => {
      if (!d) return;
      $("#c-domain").value = d;
      $("#c-out").innerHTML = `<div class="card muted">Asking the registry…</div>`;
      const r = await api(`/api/check?domain=${encodeURIComponent(d)}`);
      PAGE.check.show(r);
      PAGE.check.history();
    });
    $("#c-go").onclick = () => lookup();
    $("#c-domain").onkeydown = (e) => e.key === "Enter" && lookup();
    $("#c-clear").onclick = run(async () => { if (confirm("Clear the lookup history?")) { await api("/api/lookups", { method: "DELETE" }); PAGE.check.history(); } });
    $("#c-hist").onclick = (e) => { const t = e.target.closest("[data-again]"); if (t) lookup(null, t.dataset.again); };
    PAGE.check.history();
  },
  show(r) {
    const verdict = PAGE.check.VERDICT[r.stage] || r.stage;
    const row = (k, v) => `<tr><td class="muted" style="width:170px">${k}</td><td>${v}</td></tr>`;
    $("#c-out").innerHTML = `
      <div class="card"><div class="row between"><div><div class="muted">${domainName(r.domain)}</div><div class="verdict">${esc(verdict)}</div></div>
        <div style="text-align:right"><div class="muted">Estimated drop</div><div class="mono" style="font-size:18px">${dt(r.estimated_drop)} ${r.estimated_drop ? "UTC" : ""}</div>
        ${r.estimated_drop ? `<div class="muted">${ago(r.estimated_drop)}</div>` : ""}
        ${r.confidence ? `<div>Confidence ${st(r.confidence === "HIGH" ? "caught" : r.confidence === "MEDIUM" ? "running" : "paused").replace(/>[^<]*</, `>${esc(r.confidence)}<`)}</div>` : ""}</div></div>
        <p class="muted">${esc(r.note || PAGE.check.STAGES[r.stage] || "")}</p>
        ${r.timeline?.length ? `<div class="timeline">${r.timeline.map((t) => `<div class="${t.current ? "cur" : ""}" title="${esc(PAGE.check.STAGES[t.stage] || "")}"><b>${t.stage.replace("_", " ")}</b>${t.start ? dt(t.start) : t.stage === "active" ? "—" : ""}${t.end ? " →<br>" + dt(t.end) : ""}<div class="desc">${esc(PAGE.check.STAGES[t.stage] || "")}</div></div>`).join("")}</div>` : ""}
      </div>
      ${r.stage === "error" ? "" : `<div class="card"><h3>Registry record <span class="muted">via ${esc((r.source || "").toUpperCase())}</span></h3>
        <table><tbody>
        ${row("Statuses", (r.statuses || []).map((x) => `<span class="pill">${esc(x)}</span>`).join(" ") || "-")}
        ${row("Registrar", r.registrar ? `${esc(r.registrar)}${r.registrar_iana_id ? ` <span class="muted">· IANA ${esc(r.registrar_iana_id)}</span>` : ""}` : "-")}
        ${row("Registered", `<span class="mono">${dt(r.registered)}</span>`)}
        ${row("Expires", `<span class="mono">${dt(r.expires)}</span>`)}
        ${row("Last changed", `<span class="mono">${dt(r.last_changed)}</span>`)}
        ${row("Nameservers", (r.nameservers || []).map((n) => `<span class="mono">${esc(n)}</span>`).join("<br>") || "-")}
        ${row("DNSSEC", r.dnssec == null ? "-" : r.dnssec ? "Signed" : "Unsigned")}
        ${row("Answered by", `<span class="mono">${esc(r.server || "-")}</span>`)}
        ${row("Checked at", `<span class="mono">${dt(r.checked_at)} UTC</span>`)}
        </tbody></table>
        <details style="margin-top:10px"><summary>Raw answer</summary><pre class="raw">${esc(typeof r.raw === "string" ? r.raw : JSON.stringify(r.raw, null, 2))}</pre></details></div>`}
      ${["pending_delete", "redemption", "grace", "available"].includes(r.stage) ? `<div class="card row gap"><span class="muted">Act on it:</span><button class="btn" id="c-watch">Watch it (auto-register)</button><button class="btn" id="c-sched">Schedule a drop window</button><button class="btn" id="c-race">Send to manual race</button></div>` : ""}`;
    $("#c-watch")?.addEventListener("click", run(async () => { await api("/api/watches", { method: "POST", body: { domains: r.domain, every_min: 15, registrar: (S.accounts.find((a) => a.enabled) || { registrar: "dryrun" }).registrar } }); toast("Added to Auto-register"); }));
    $("#c-race")?.addEventListener("click", () => { S.race.domains = localStorage.dcDomains = lines((S.race.domains || "") + "\n" + r.domain).join("\n"); go("race"); });
    $("#c-sched")?.addEventListener("click", async () => {
      await go("schedule");
      $("#s-domain").value = r.domain;
      if (r.estimated_drop) {
        const d = new Date(r.estimated_drop), pad = (x) => String(x).padStart(2, "0");
        const hm = (t) => `${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}:00`;
        $("#s-date").value = r.estimated_drop.slice(0, 10);
        $("#s-start").value = hm(new Date(d - 5 * 60000)); $("#s-end").value = hm(new Date(+d + 60 * 60000));
      }
    });
  },
  async history() {
    const box = $("#c-hist"); if (!box) return;
    const h = await api("/api/lookups?limit=50");
    $("#c-stats").html = stats([["Lookups", h.stats.lookups], ["Available", h.stats.available, "ok"], ["Pending delete", h.stats.dropping, "warn"]]);
    box.html = `<div class="table-wrap"><table><thead><tr><th>Domain</th><th>Result</th><th>Expires</th><th>Est. drop</th><th>Confidence</th><th>Source</th><th>Checked</th><th></th></tr></thead><tbody>
      ${h.rows.map((x) => `<tr><td><b>${domainName(x.domain)}</b></td><td>${esc(PAGE.check.VERDICT[x.stage] || x.stage)}</td><td class="mono">${dt(x.expires)}</td><td class="mono">${dt(x.estimated_drop)}</td><td>${esc(x.confidence || "")}</td><td>${esc((x.source || "").toUpperCase())}</td><td>${ago(x.at)}</td><td><button class="btn sm" data-again="${esc(x.domain)}">Again</button></td></tr>`).join("") || `<tr><td colspan="8" class="muted">No lookups yet.</td></tr>`}
      </tbody></table></div>`;
  },
};

// ---------------------------------------------------------------- registrar accounts
function accountFields(r, cfg) {
  const field = (f) => f.kind === "bool"
          ? `<label class="inline"><input type="checkbox" data-f="${f.name}" ${(cfg[f.name] ?? f.default) ? "checked" : ""}> ${esc(f.label)}</label>`
          : `<label>${esc(f.label)}${f.required ? " *" : ""}<input data-f="${f.name}" type="${f.secret ? "password" : f.kind === "number" ? "number" : "text"}" step="any" value="${esc(cfg[f.name] ?? f.default ?? "")}" placeholder="${esc(f.help || "")}"></label>`;
  if (r.key !== "godaddy") return `<div class="form">${r.fields.map(field).join("")}</div>`;
  const fields = Object.fromEntries(r.fields.map(f => [f.name, f]));
  return `<div class="gd-auth">
    <div>${field(fields.pat)}
      <small class="muted">${esc(fields.pat.help)}. A token takes priority over v1 credentials.</small>
    </div>
    <details ${!cfg.pat && cfg.api_key ? "open" : ""}>
      <summary>Use an API key instead · v1</summary>
      <p class="muted">For v1, leave the token blank and supply all three fields below.</p>
      <div class="form">${[fields.api_key, fields.api_secret, fields.client_ip].map(field).join("")}</div>
    </details>
    ${field(fields.ote)}
  </div>`;
}

PAGE.accounts = {
  async render() {
    await loadMeta();
    const have = new Map(S.accounts.map((a) => [a.registrar, a]));
    if (S.page !== "accounts") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="card"><h3>Your accounts <span class="muted">(drag to set the order used in races and menus)</span></h3>
        <div id="a-list">${S.accounts.map((a) => `<div class="switch draggable" draggable="true" data-k="${a.registrar}" style="margin-bottom:6px">
          <div><b>${esc(a.label)}</b> <span class="muted">${esc(a.protocol)} · ${esc(a.rate_note)}</span></div>
          <div class="row gap"><button class="btn sm" data-edit="${a.registrar}">Edit</button><button class="btn sm" data-test="${a.registrar}">Test</button>${toggle("t-" + a.registrar, a.enabled)}</div></div>`).join("") || `<p class="muted">None yet. Add one below. Credentials stay in your own database on this machine.</p>`}</div>
      </div>
      <div class="card"><h3>Add or edit an account</h3>
        <div class="tabs" id="a-pick">${S.registrars.map((r) => `<span class="tab" data-pick="${r.key}">${have.has(r.key) ? "✓ " : ""}${esc(r.label)}${r.supports_coupon ? ' <span title="takes coupon codes">🏷</span>' : ""}</span>`).join("")}</div>
        <div id="a-form" class="muted">Pick a registrar above.</div>
      </div>
    </div>`;
    const form = (key) => {
      const r = S.registrars.find((x) => x.key === key), cfg = have.get(key)?.config || {};
      $$("#a-pick [data-pick]").forEach(t => t.classList.toggle("on", t.dataset.pick === key));
      $("#a-form").className = "";
      $("#a-form").innerHTML = `<p><b>${esc(r.label)}</b> <span class="muted">${esc(r.protocol)} · rate limit: ${esc(r.rate_note)}</span></p>
        ${r.needs_contact ? `<p class="muted">Uses the registrant contact from <a data-go="settings">Settings</a>.</p>` : ""}
        ${r.supports_coupon ? `<p class="muted">🏷 Takes coupon codes. A default coupon here is used on every registration through this account; a race, window or watch can set its own instead.</p>` : ""}
        ${accountFields(r, cfg)}
        <div class="row gap account-actions">
        <button class="btn primary" id="a-save">Save</button>${have.has(key) ? `<button class="btn danger" id="a-del">Remove</button>` : ""}</div>`;
      $("[data-go]", $("#a-form"))?.addEventListener("click", () => go("settings"));
      $("#a-save").onclick = run(async () => {
        const config = {}; $$("[data-f]", $("#a-form")).forEach((i) => (config[i.dataset.f] = i.type === "checkbox" ? i.checked : i.value));
        await api(`/api/accounts/${key}`, { method: "PUT", body: { config, enabled: have.get(key)?.enabled ?? true } });
        toast(`${r.label} saved`); S.race.pool = null; PAGE.accounts.render();
      });
      $("#a-del")?.addEventListener("click", run(async () => { if (confirm(`Remove ${r.label}?`)) { await api(`/api/accounts/${key}`, { method: "DELETE" }); S.race.pool = null; PAGE.accounts.render(); } }));
    };
    $("#a-pick").onclick = (e) => {
      const t = e.target.closest("[data-pick]"); if (!t) return;
      form(t.dataset.pick);
    };
    $$("[data-edit]").forEach((b) => (b.onclick = () => form(b.dataset.edit)));
    $$("[data-test]").forEach((b) => (b.onclick = run(async () => {
      const d = prompt("Check which domain?", "example.com"); if (!d) return;
      const r = await api(`/api/accounts/${b.dataset.test}/test`, { method: "POST", body: { domain: d } });
      toast(r.available == null ? `Check failed: ${r.message}` : `${d}: ${r.available ? "available" : "not available"}${r.price ? ` · ${r.price} ${r.currency}` : ""}`, 6000);
    })));
    $$("#a-list .toggle").forEach((t) => (t.onclick = run(async () => {
      const key = t.id.slice(2), a = have.get(key), on = !t.classList.contains("on");
      await api(`/api/accounts/${key}`, { method: "PUT", body: { config: a.config, enabled: on } });
      t.classList.toggle("on", on); S.race.pool = null; loadMeta();
    })));
    let drag = null;
    const list = $("#a-list");
    list.addEventListener("dragstart", (e) => { drag = e.target.closest("[data-k]"); drag?.classList.add("dragging"); });
    list.addEventListener("dragover", (e) => {
      e.preventDefault(); const over = e.target.closest("[data-k]"); if (!drag || !over || over === drag) return;
      const after = e.clientY > over.getBoundingClientRect().top + over.offsetHeight / 2;
      list.insertBefore(drag, after ? over.nextSibling : over);
    });
    list.addEventListener("dragend", run(async () => {
      drag?.classList.remove("dragging"); drag = null;
      await api("/api/accounts/order", { method: "POST", body: { keys: $$("[data-k]", list).map((x) => x.dataset.k) } });
      S.race.pool = null; loadMeta();
    }));
  },
};

// ---------------------------------------------------------------- settings
PAGE.settings = {
  async render() {
    const s = await api("/api/settings");
    const c = s.contact || {};
    const cf = [["first_name", "First name"], ["last_name", "Last name"], ["organization", "Organization"], ["email", "Email"], ["phone", "Phone (+1.5555550100)"], ["address1", "Address"], ["address2", "Address 2"], ["city", "City"], ["state", "State / province"], ["postal_code", "Postal code"], ["country", "Country (2 letters)"]];
    const inp = (grp, k, label, v, type = "text") => `<label>${label}<input data-g="${grp}" data-k="${k}" type="${type}" value="${esc(v ?? "")}"></label>`;
    if (S.page !== "settings") return; // left this page while it loaded
    $("#page").innerHTML = `
    <div class="stack">
      <div class="card"><h3>Registrant contact</h3><p class="muted">Used by registrars that take contact details with each registration (Namecheap, GoDaddy, Gandi, Route 53).</p>
        <div class="form">${cf.map(([k, l]) => inp("contact", k, l, c[k])).join("")}</div></div>
      <div class="card"><h3>Email (SMTP)</h3><p class="muted">Any SMTP server. For Gmail use smtp.gmail.com, port 587, and an app password.</p>
        <div class="form">${inp("smtp", "host", "Host", s.smtp.host)}${inp("smtp", "port", "Port", s.smtp.port, "number")}${inp("smtp", "username", "Username", s.smtp.username)}${inp("smtp", "password", "Password", s.smtp.password, "password")}${inp("smtp", "from", "From", s.smtp.from)}${inp("smtp", "to", "Send alerts to", s.smtp.to)}
        <label class="inline"><input type="checkbox" data-g="smtp" data-k="starttls" ${s.smtp.starttls ? "checked" : ""}> STARTTLS</label>
        <button class="btn" id="st-test">Send test email</button></div>
        <div class="row gap" style="margin-top:12px"><span class="muted">Alert me (email and Telegram) when:</span>
        ${[["caught", "a domain is caught"], ["available", "a watched name frees up"], ["lost", "a name is lost"], ["price_change", "a price moves"], ["daily_list", "the daily list is ready"]].map(([k, l]) => `<label class="inline"><input type="checkbox" data-g="notify" data-k="${k}" ${s.notify[k] ? "checked" : ""}> ${l}</label>`).join("")}</div></div>
      <div class="card"><h3>Telegram</h3><p class="muted">Get every alert on your phone too. In Telegram, message <b>@BotFather</b>, send <code>/newbot</code> and copy the token it gives you. Paste it here and save, open your new bot and press <b>Start</b>, then press <b>Find my chat ID</b>. For a group or channel, add the bot to it and send a message there first.</p>
        <div class="form">${inp("telegram", "bot_token", "Bot token", s.telegram.bot_token, "password")}${inp("telegram", "chat_id", "Chat ID", s.telegram.chat_id)}
        <label class="inline"><input type="checkbox" data-g="telegram" data-k="enabled" ${s.telegram.enabled !== false ? "checked" : ""}> Send alerts to Telegram</label>
        <div class="row gap"><button class="btn" id="tg-find">Find my chat ID</button><button class="btn" id="tg-test">Send test message</button></div></div>
        <p class="muted">The alerts you tick under Email are sent here too.</p></div>
      <div class="card"><h3>Marketplace keys (price alerts)</h3>
        <div class="form">${inp("sedo", "partner_id", "Sedo partner ID", s.sedo.partner_id)}${inp("sedo", "sign_key", "Sedo sign key", s.sedo.sign_key, "password")}${inp("godaddy_auctions", "api_key", "GoDaddy Auctions API key", s.godaddy_auctions.api_key, "password")}</div></div>
      <div class="card"><h3>Auto-armed drop windows</h3><p class="muted">When a watched name enters pending delete, a window is scheduled around its predicted drop.</p>
        <div class="form">${inp("window", "lead_minutes", "Start (minutes before)", s.window.lead_minutes, "number")}${inp("window", "after_minutes", "Keep going (minutes after)", s.window.after_minutes, "number")}${inp("window", "interval_ms", "Interval (ms)", s.window.interval_ms, "number")}</div></div>
      <div><button class="btn primary" id="st-save">Save settings</button></div>
    </div>`;
    const collect = () => {
      const out = {};
      $$("[data-g]").forEach((i) => {
        const g = (out[i.dataset.g] ||= {});
        g[i.dataset.k] = i.type === "checkbox" ? i.checked : i.type === "number" ? Number(i.value) : i.value;
      });
      return out;
    };
    $("#st-save").onclick = run(async () => { await api("/api/settings", { method: "PUT", body: collect() }); toast("Settings saved"); });
    $("#st-test").onclick = run(async () => { await api("/api/settings", { method: "PUT", body: collect() }); await api("/api/settings/test-email", { method: "POST" }); toast("Test email sent"); });
    $("#tg-find").onclick = run(async () => {
      await api("/api/settings", { method: "PUT", body: collect() });
      const r = await api("/api/settings/telegram-chat", { method: "POST" });
      $('[data-g="telegram"][data-k="chat_id"]').value = r.chat_id;
      toast(`Chat found${r.name ? ": " + r.name : ""}. Press Send test message.`);
    });
    $("#tg-test").onclick = run(async () => { await api("/api/settings", { method: "PUT", body: collect() }); await api("/api/settings/test-telegram", { method: "POST" }); toast("Test message sent to Telegram"); });
  },
};

boot().catch((e) => toast(e.message));
