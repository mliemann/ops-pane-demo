// Data source for the served dashboard: reads the server's read-only API (same origin).
// The static demo replaces this file with one that carries the data inline and makes no requests.
"use strict";
window.opsPaneLive = true;
window.opsPaneLoad = async () => {
  const res = await fetch("api/state", { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
};
