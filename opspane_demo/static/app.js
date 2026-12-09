// Ops Pane demo: renders the state that data-source.js loads (the server's API, or data baked into the static
// demo). Every value goes in through text nodes, never as HTML. This file makes no network calls itself.
"use strict";

const SCREENS = {
  overview: { title: "Overview", numeral: "I" },
  nodes: { title: "Nodes", numeral: "II" },
  jobs: { title: "Jobs", numeral: "III" },
  prs: { title: "PRs and CI", numeral: "IV" },
};
const LEVEL_WORD = { ok: "OK", unknown: "Not reported", warning: "Warning", critical: "Critical" };
const LEVEL_ICON = { ok: "✓", unknown: "?", warning: "!", critical: "✕" };
const THEME_KEY = "ops-pane-demo-theme";
let current = "overview";
let data = null;

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") node.className = v;
    else node.setAttribute(k, v);
  }
  for (const c of children) {
    if (c === null || c === undefined) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

// A status colour is never the only signal: each badge carries an icon and a word.
function badge(level) {
  return el("span", { class: `badge ${level}` }, el("span", { "aria-hidden": "true" }, LEVEL_ICON[level] || "?"),
    " ", LEVEL_WORD[level] || level);
}

function subTitle(numeral, text) {
  return el("div", { class: "section-title" }, el("span", { class: "numeral", "aria-hidden": "true" }, numeral),
    el("h3", {}, text), el("span", { class: "rule", "aria-hidden": "true" }));
}

function tile(label, value, screen) {
  const stale = value === null;
  const level = stale ? "unknown" : value > 0 ? "warning" : "ok";
  const button = el("button", { type: "button", class: `frame tile ${level === "warning" ? "warning" : ""}` },
    el("span", { class: "tile-label" }, label),
    el("p", { class: stale ? "metric small" : "metric" }, stale ? "Stale: not counted" : String(value)),
    badge(level));
  button.addEventListener("click", () => go(screen));
  return button;
}

function renderOverview() {
  const o = data.overview;
  const wrap = el("div", {});
  wrap.append(el("div", { class: "tiles" },
    tile(`Nodes needing a look, of ${o.nodes_total}`, o.nodes_needing_a_look, "nodes"),
    tile("Jobs late or failed", o.jobs_late_or_failed, "jobs"),
    tile("PRs waiting on the owner", o.prs_needing_owner, "prs"),
    tile("Repos failing CI on main", o.ci_failing, "prs")));
  const list = el("ul", { class: "plain rows" });
  for (const n of data.nodes) list.append(el("li", {}, badge(n.level), " ", el("strong", {}, n.name), " — ", n.summary));
  wrap.append(subTitle("◆", "Every node"), el("div", { class: "frame" }, list));
  return wrap;
}

function renderNodes() {
  const grid = el("div", { class: "grid" });
  for (const n of data.nodes) {
    const frameLevel = n.level === "warning" || n.level === "critical" ? n.level : "";
    grid.append(el("article", { class: `frame ${frameLevel}`, tabindex: "0", "aria-label": `${n.name}, ${LEVEL_WORD[n.level]}` },
      el("div", { class: "card-head" }, el("h3", {}, n.name), badge(n.level)),
      el("p", { class: "muted" }, `${n.role} · ${n.address}`),
      n.system ? el("p", { class: "muted" }, n.system) : null,
      el("dl", {},
        el("dt", {}, "Disk"), el("dd", {}, n.disk),
        el("dt", {}, "CPU"), el("dd", {}, n.cpu),
        el("dt", {}, "Memory"), el("dd", {}, `${n.memory} pressure`),
        el("dt", {}, "Swap today"), el("dd", {}, n.swap),
        el("dt", {}, "Uptime"), el("dd", {}, n.uptime),
        el("dt", {}, "Last report"), el("dd", {}, n.last_report),
        el("dt", {}, "Activity"), el("dd", {}, n.activity)),
      n.level === "ok" ? null : el("p", { class: "summary" }, n.summary)));
  }
  return grid;
}

function renderJobs() {
  const list = el("ul", { class: "plain rows" });
  for (const j of data.jobs) {
    list.append(el("li", {}, badge(j.level), " ", el("strong", {}, j.name),
      j.host ? el("span", { class: "muted" }, ` on ${j.host}`) : null, " — ", j.text));
  }
  return el("div", { class: "frame" }, list);
}

function renderPRs() {
  const wrap = el("div", { class: "stack" });
  for (const r of data.repos) {
    const rows = el("ul", { class: "plain rows" });
    for (const pr of r.prs) {
      rows.append(el("li", {}, el("strong", {}, `#${pr.number}`), " ", pr.title, " ",
        el("span", { class: `pill ${pr.state}` }, pr.state_text), " ", el("span", { class: "muted" }, `updated ${pr.age_text}`)));
    }
    const frameLevel = r.ci_level === "critical" ? "critical" : "";
    wrap.append(el("section", { class: `frame ${frameLevel}` },
      el("div", { class: "card-head" }, el("h3", {}, r.name),
        el("span", { class: "muted" }, "CI on main: ", badge(r.ci_level), ` (${r.ci_main})`)), rows));
  }
  return wrap;
}

const RENDER = { overview: renderOverview, nodes: renderNodes, jobs: renderJobs, prs: renderPRs };

function renderIntro() {
  for (const slot of document.querySelectorAll('[data-fill="nodes"]')) slot.textContent = String(data.nodes.length);
}

function renderBanner() {
  const b = document.getElementById("banner");
  const parts = [`Demo mode: synthetic data from seed ${data.seed}, generated ${data.generated}.`];
  if (data.file_stale) parts.push(`Stale: ${data.file_age_min} min old, nothing counted.`);
  b.textContent = parts.join(" ");
  b.className = data.file_stale ? "banner warning" : "banner";
}

function show(screen) {
  if (!SCREENS[screen]) screen = "overview";
  current = screen;
  document.getElementById("screen-title").textContent = SCREENS[screen].title;
  document.getElementById("screen-numeral").textContent = SCREENS[screen].numeral;
  document.title = `${SCREENS[screen].title} · Ops Pane demo`;
  for (const btn of document.querySelectorAll("[data-screen]")) {
    btn.setAttribute("aria-current", btn.dataset.screen === screen ? "page" : "false");
  }
  document.getElementById("screen").replaceChildren(data ? RENDER[screen]() : el("p", {}, "Loading…"));
}

function go(screen) {
  if (location.hash !== `#${screen}`) location.hash = screen;
  else show(screen);
}

async function refresh() {
  try {
    data = await window.opsPaneLoad();
    renderBanner();
    renderIntro();
  } catch (err) {
    const b = document.getElementById("banner");
    b.textContent = `Could not read the demo data (${err.message}). Showing the last good data.`;
    b.className = "banner critical";
  }
  show(current);
  document.body.dataset.ready = "true";
}

function effectiveTheme() {
  const set = document.documentElement.dataset.theme;
  if (set === "light" || set === "dark") return set;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(theme) {
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  const btn = document.getElementById("theme");
  const mode = effectiveTheme();
  btn.dataset.mode = mode;
  btn.setAttribute("aria-label", mode === "dark" ? "Switch to light mode" : "Switch to dark mode");
}

document.addEventListener("DOMContentLoaded", () => {
  let saved = null;
  try { saved = localStorage.getItem(THEME_KEY); } catch { /* storage may be off */ }
  applyTheme(saved);
  document.getElementById("theme").addEventListener("click", () => {
    const next = effectiveTheme() === "dark" ? "light" : "dark";
    try { localStorage.setItem(THEME_KEY, next); } catch { /* storage may be off */ }
    applyTheme(next);
  });
  for (const btn of document.querySelectorAll("[data-screen]")) btn.addEventListener("click", () => go(btn.dataset.screen));
  document.getElementById("refresh").addEventListener("click", refresh);
  document.addEventListener("keydown", (e) => {
    if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey) return;
    const keys = Object.keys(SCREENS);
    if (e.key >= "1" && e.key <= String(keys.length)) go(keys[Number(e.key) - 1]);
    if (e.key === "r" || e.key === "R") refresh();
  });
  window.addEventListener("hashchange", () => show(location.hash.slice(1)));
  current = SCREENS[location.hash.slice(1)] ? location.hash.slice(1) : "overview";
  refresh();
  if (window.opsPaneLive) setInterval(refresh, 60000);
});
