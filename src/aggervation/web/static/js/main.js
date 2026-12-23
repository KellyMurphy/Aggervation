// Starting the page: load both board layouts, then the home screen or a linked game.
"use strict";

// ---------- Start ----------

(async function init() {
  for (const n of [4, 6]) layouts[n] = await (await fetch(`/api/layout?seats=${n}`)).json();
  useLayout(4);
  if (location.pathname === "/learn") return enterLessons();
  const m = location.pathname.match(/^\/g\/([^/]+)/);
  const linked = m ? normalizeCode(decodeURIComponent(m[1])) : null;
  if (linked) {
    $("code-input").value = linked;
    if (localStorage.aggName) return enterRoom(linked);
    showScreen("home");
    $("name").focus();
    showError("Enter your name, then press Join");
    return;
  }
  showScreen("home");
  offerSaved();
})();
