// SPDX-FileCopyrightText: 2026 Julien Bayle
// SPDX-License-Identifier: MIT

/**
 * The app's memory, in each page it serves: the mode in use is kept in this
 * browser, and /app/ opens it again, Grid the first time.
 */
const MODES = ["grid", "mixer", "device", "surfaces", "tablet"], KEY = "liveoscquery.mode";
const here = location.pathname.slice(location.pathname.lastIndexOf("/") + 1);

if (MODES.includes(here)) {
  try { localStorage.setItem(KEY, here); } catch { /* a browser that keeps nothing opens Grid */ }
} else {
  let kept = null;
  try { kept = localStorage.getItem(KEY); } catch { /* the same */ }
  location.replace((MODES.includes(kept) ? kept : "grid") + location.search);
}
