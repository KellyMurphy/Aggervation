// The first screen: theme, name, making or joining a game.
"use strict";

// ---------- Home ----------

$("name").value = localStorage.aggName || "";

// Theme: each player's own choice, kept in this browser. index.html applies it before first paint.
const themeControls = [$("theme"), $("game-theme")];
// Share the same choices in the waiting room and during play.
$("game-theme").replaceChildren(...Array.from($("theme").options, (option) => option.cloneNode(true)));
// Up North unless they've picked another. ("default" is the value for the Classic look, kept so
// choices saved before Up North became the default still work.)
const savedTheme = ["default", "gameday", "lakeside"].includes(localStorage.aggTheme) ? localStorage.aggTheme : "lakeside";
for (const control of themeControls) {
  control.value = savedTheme;
  control.onchange = () => {
    const theme = control.value;
    localStorage.aggTheme = theme;
    for (const other of themeControls) other.value = theme;
    if (theme === "default") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    // Rebuilding removes the animation layer: settle any travelling pegs first.
    // Keep the selected card, swap choice, and split-seven preview intact.
    stopMoveAnimation();
    boardBuilt = false;
    if (state) render();
  };
}

function showError(msg) {
  const id = !code ? "home-error" : state?.lesson ? "lesson-error" : state?.phase === "lobby" ? "lobby-error" : "table-error";
  $(id).textContent = msg;
  if (id === "lesson-error") readAloud(msg); // only if they asked for the lessons to be read out
}

function clearErrors() {
  for (const id of ["home-error", "lobby-error", "table-error", "lesson-error"]) $(id).textContent = "";
}

function getName() {
  const name = $("name").value.trim();
  if (!name) {
    showError("Please enter your name first");
    $("name").focus();
    return null;
  }
  localStorage.aggName = name;
  return name;
}

function normalizeCode(text) {
  const s = (text || "").replace(/[^a-z0-9]/gi, "").toUpperCase();
  return s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4)}` : null;
}

$("create").onclick = async () => {
  const name = getName();
  if (!name) return;
  const r = await fetch("/api/rooms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token, name }),
  });
  if (!r.ok) return showError("Couldn't create a game - try again");
  enterRoom((await r.json()).code);
};

async function joinFromInput() {
  const name = getName();
  if (!name) return;
  const c = normalizeCode($("code-input").value);
  if (!c) return showError("Codes look like XU8R-D4FG");
  const r = await fetch(`/api/rooms/${c}`);
  if (!r.ok) return showError(`No game with code ${c}`);
  enterRoom(c);
}

$("join").onclick = joinFromInput;
$("code-input").addEventListener("keydown", (e) => { if (e.key === "Enter") joinFromInput(); });
$("code-input").addEventListener("input", (e) => {
  const raw = e.target.value.replace(/[^a-z0-9]/gi, "").toUpperCase().slice(0, 8);
  e.target.value = raw.length > 4 ? `${raw.slice(0, 4)}-${raw.slice(4)}` : raw;
});

// The list of changes is its own page (changes.html).
$("whats-new").onclick = () => { location.href = "/whats-new"; };
