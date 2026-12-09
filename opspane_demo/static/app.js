// Ops Pane demo: renders /api/state. Every value goes in through textContent, never as HTML.
"use strict";

const SCREENS = { overview: "Overview", nodes: "Nodes", jobs: "Jobs", prs: "PRs and CI" };
const LEVEL_WORD = { ok: "OK", unknown: "Not reported", warning: "Warning", critical: "Critical" };
const LEVEL_ICON = { ok: "✓", unknown: "?", warning: "!", critical: "✕" };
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

// A status dot is never the only signal: it carries an icon and a word.
function badge(level) {
  return el("span", { class: `badge ${level}` }, el("span", { "aria-hidden": "true" }, LEVEL_ICON[level] || "?"),
    " ", LEVEL_WORD[level] || level);
}

function countLine(label, value, screen) {
  const shown = value === null ? "Stale: not counted" : String(value);
  const level = value === null ? "unknown" : value > 0 ? "warning" : "ok";
  const button = el("button", { type: "button", class: "line" }, badge(level), " ", label, ": ", shown);
  button.addEventListener("click", () => show(screen));
  return button;
}

function renderOverview() {
  const o = data.overview;
  const wrap = el("div", { class: "stack" });
  wrap.append(
    countLine(`Nodes needing a look (of ${o.nodes_total})`, o.nodes_needing_a_look, "nodes"),
    countLine("Jobs late or failed", o.jobs_late_or_failed, "jobs"),
    countLine("PRs waiting on the owner", o.prs_needing_owner, "prs"),
    countLine("Repos with CI failing on main", o.ci_failing, "prs"),
  );
  const list = el("ul", { class: "plain" });
  for (const n of data.nodes) list.append(el("li", {}, badge(n.level), " ", n.name, " — ", n.summary));
  wrap.append(el("h3", {}, "Nodes"), list);
  return wrap;
}

function renderNodes() {
  const grid = el("div", { class: "grid" });
  for (const n of data.nodes) {
    const card = el("article", { class: `card ${n.level}`, tabindex: "0", "aria-label": `${n.name}, ${LEVEL_WORD[n.level]}` },
      el("header", {}, el("h3", {}, n.name), badge(n.level)),
      el("p", { class: "muted" }, `${n.role} · ${n.address}`),
      el("dl", {},
        el("dt", {}, "Disk"), el("dd", {}, n.disk),
        el("dt", {}, "Swap today"), el("dd", {}, n.swap),
        el("dt", {}, "Memory"), el("dd", {}, n.memory),
        el("dt", {}, "Last report"), el("dd", {}, n.age_min === null ? "Never" : `${n.age_min} min ago`),
        el("dt", {}, "Session"), el("dd", {}, n.session)),
      n.level === "ok" ? null : el("p", { class: "summary" }, n.summary));
    grid.append(card);
  }
  return grid;
}

function renderJobs() {
  const list = el("ul", { class: "plain rows" });
  for (const j of data.jobs) list.append(el("li", {}, badge(j.level), " ", el("strong", {}, j.name), " — ", j.text));
  return list;
}

function renderPRs() {
  const wrap = el("div", { class: "stack" });
  for (const r of data.repos) {
    const rows = el("ul", { class: "plain rows" });
    for (const pr of r.prs) {
      rows.append(el("li", {}, `#${pr.number} `, pr.title, " ",
        el("span", { class: `pill ${pr.state}` }, pr.state_text), " ", el("span", { class: "muted" }, `${pr.age_hours} h`)));
    }
    wrap.append(el("section", { class: "card" },
      el("header", {}, el("h3", {}, r.name), el("span", {}, "CI on main: ", badge(r.ci_level), " ", r.ci_main)), rows));
  }
  return wrap;
}

const RENDER = { overview: renderOverview, nodes: renderNodes, jobs: renderJobs, prs: renderPRs };

function renderBanner() {
  const b = document.getElementById("banner");
  const parts = [`Demo mode: synthetic data from seed ${data.seed}, generated ${data.generated}.`];
  if (data.file_stale) parts.push(`Stale: ${data.file_age_min} min old, nothing counted.`);
  b.textContent = parts.join(" ");
  b.className = data.file_stale ? "banner warning" : "banner";
}

function show(screen) {
  current = screen;
  document.getElementById("screen-title").textContent = SCREENS[screen];
  for (const btn of document.querySelectorAll("[data-screen]")) {
    btn.setAttribute("aria-current", btn.dataset.screen === screen ? "page" : "false");
  }
  const target = document.getElementById("screen");
  target.replaceChildren(data ? RENDER[screen]() : el("p", {}, "Loading…"));
}

async function refresh() {
  try {
    const res = await fetch("/api/state", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    data = await res.json();
    renderBanner();
  } catch (err) {
    const b = document.getElementById("banner");
    b.textContent = `Could not read the demo data (${err.message}). Showing the last good data.`;
    b.className = "banner critical";
  }
  show(current);
}

document.addEventListener("DOMContentLoaded", () => {
  for (const btn of document.querySelectorAll("[data-screen]")) btn.addEventListener("click", () => show(btn.dataset.screen));
  document.getElementById("refresh").addEventListener("click", refresh);
  document.addEventListener("keydown", (e) => {
    if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey) return;
    const keys = Object.keys(SCREENS);
    if (e.key >= "1" && e.key <= String(keys.length)) show(keys[Number(e.key) - 1]);
    if (e.key === "r" || e.key === "R") refresh();
  });
  refresh();
  setInterval(refresh, 60000);
});
