// Switching screens, the waiting room, dialogs, saved games, house rules and bug reports.
"use strict";

// ---------- Rendering ----------

function showScreen(name) {
  for (const id of ["home", "lobby", "table"]) $(id).classList.toggle("hidden", id !== name);
  $("chat").classList.toggle("hidden", name === "home");
}

function render() {
  if (!state) return;
  if (state.phase === "lobby") {
    showScreen("lobby");
    renderLobby();
  } else {
    showScreen("table");
    renderTable();
    renderLesson();
  }
}

function seatStyle(el, color) {
  el.style.setProperty("--seat", HEX[color]);
  el.style.setProperty("--seat-text", lighten(HEX[color]));
  el.style.setProperty("--seat-ink", darken(HEX[color]));
}

function renderLobby() {
  const s = state;
  $("code").textContent = s.code;
  const seats = $("seats");
  seats.innerHTML = "";
  for (const color of COLORS) {
    const seat = s.seats[color];
    const mine = s.you.seat === color;
    const row = document.createElement("div");
    row.className = "seat" + (mine ? " mine" : "");
    seatStyle(row, color);

    const who = document.createElement("div");
    who.className = "who";
    let name = seat.kind === "empty" ? "Empty seat" : seat.name;
    if (mine) name += " (you)";
    if (seat.host) name += " - host";
    if (seat.kind === "human" && !seat.connected) name += " - disconnected";
    who.innerHTML = `<span class="color">${title(color)}</span> <span class="name"></span>`;
    who.querySelector(".name").textContent = name;
    addMarkKey(who, color);
    row.appendChild(who);

    const button = (label, msg) => {
      const b = document.createElement("button");
      b.textContent = label;
      b.onclick = () => send(msg);
      row.appendChild(b);
    };
    if (seat.kind === "empty" && !mine) button("Sit here", { type: "sit", seat: color });
    if (mine) button("Leave seat", { type: "stand" });
    if (s.you.host) {
      if (seat.kind === "computer") button("Remove computer", { type: "computer", seat: color, on: false });
      else if (seat.kind === "empty" || (seat.kind === "human" && !seat.connected))
        button("Add computer", { type: "computer", seat: color, on: true });
    }
    seats.appendChild(row);
  }

  $("players-count").value = String(s.seat_count || 4);
  $("players-count").disabled = !s.you.host;
  const teams = s.seat_count === 6
    ? [[2, "3 teams of 2: Red & Blue, Green & Yellow, Orange & Purple"],
       [3, "2 teams of 3: Red, Orange & Yellow vs Green, Blue & Purple"], [1, "Everyone for themselves"]]
    : [[2, "Partners: Red & Blue vs Green & Yellow"], [1, "Everyone for themselves"]];
  const pick = $("teams");
  if (pick.dataset.seats !== String(s.seat_count)) {
    pick.replaceChildren(...teams.map(([size, text]) => new Option(text, String(size))));
    pick.dataset.seats = String(s.seat_count);
  }
  pick.value = String(s.team_size ?? (s.partners ? 2 : 1));
  pick.disabled = !s.you.host;
  $("hard").checked = !!s.hard;
  $("hard").disabled = !s.you.host;
  $("start").classList.toggle("hidden", !s.you.host);
  $("quit-lobby").title = s.you.host ? "Close this game for everyone" : "Leave this game";
  const empty = COLORS.filter((c) => s.seats[c].kind === "empty").length;
  $("lobby-note").textContent = s.you.host
    ? (empty ? `Start when everyone's here. ${empty} empty seat${empty > 1 ? "s" : ""} will be played by the computer.` : "Everyone's seated - start when ready.")
    : "Waiting for the host to start the game...";
  $("watchers").textContent = s.watchers.length ? `Watching: ${s.watchers.join(", ")}` : "";
}

$("teams").onchange = (e) => send({ type: "teams", size: Number(e.target.value) });
$("players-count").onchange = (e) => send({ type: "seats", count: Number(e.target.value) });
$("hard").onchange = (e) => send({ type: "hard", on: e.target.checked });
$("start").onclick = () => send({ type: "start" });
$("again").onclick = () => send({ type: "again" });
$("to-lobby").onclick = () => send({ type: "lobby" });
$("quit-lobby").onclick = quitGame;
$("quit-game").onclick = quitGame;

// The host quitting closes the game and sends everyone back to the first page;
// anyone else quitting just leaves it (their seat is freed).
async function quitGame() {
  if (!state) return;
  if (state.you.host && !(await askConfirm({
    title: "Close this game?",
    text: "Everyone at the table goes back to the first page.",
    ok: "Close game",
    cancel: "Stay",
  }))) return;
  if (!state) return; // the room may have closed while the question was open
  if (!send({ type: "quit" })) return showError("Not connected - try again in a moment");
  leaveRoom();
}

// A themed stand-in for confirm(). askDialog resolves "ok" or "cancel" for the two buttons, and
// "dismiss" for Esc or a click on the backdrop. askConfirm treats everything but OK as "no".
const confirmDialog = $("confirm-dialog");
confirmDialog.onclick = (e) => { if (e.target === confirmDialog) confirmDialog.close("dismiss"); };
function askDialog({ title, text, ok = "OK", cancel = "Cancel", okStyle = "danger" }) {
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  $("confirm-ok").textContent = ok;
  $("confirm-ok").className = okStyle;
  $("confirm-cancel").textContent = cancel;
  confirmDialog.returnValue = "dismiss";
  confirmDialog.showModal();
  $("confirm-cancel").focus(); // the safe choice is the default
  return new Promise((resolve) => {
    confirmDialog.addEventListener("close", () => resolve(confirmDialog.returnValue), { once: true });
  });
}
async function askConfirm(options) {
  return (await askDialog(options)) === "ok";
}

// ---------- Saved games (timed out partway through) ----------

function savedPost(path, body) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token, ...body }),
  });
}

function savedWhen(iso) {
  const d = new Date(iso);
  const day = d.toLocaleDateString(undefined, { weekday: "long" });
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return Date.now() - d < 6 * 24 * 3600 * 1000 ? `${day} at ${time}` : d.toLocaleDateString();
}

// If this browser had a seat in a game that timed out, ask whether to restore it or start a new
// one. ``prefer`` is the code of the game they were just in (or linked to), asked about first.
// Esc or a click outside leaves the choice for next time.
async function offerSaved(prefer = null) {
  let games;
  try {
    const r = await savedPost("/api/saved", {});
    if (!r.ok) return;
    games = (await r.json()).games;
  } catch {
    return;
  }
  const game = games.find((g) => g.code === prefer) || games[0];
  if (!game || code || confirmDialog.open) return; // nothing saved, or they've moved on already
  const players = game.players.map((p) => {
    const who = p.color === game.seat ? "you" : p.name || "empty";
    return `${title(p.color)} (${who}) ${p.home}`;
  }).join(", ");
  const choice = await askDialog({
    title: "Pick up where you left off?",
    text: `Game ${game.code} was saved ${savedWhen(game.saved_at)} because ${game.why}. ` +
      `Pegs home: ${players}.`,
    ok: "Restore saved game",
    cancel: "Start a new game",
    okStyle: "primary",
  });
  if (code) return; // they joined something else while the question was open
  if (choice === "ok") {
    const r = await savedPost("/api/saved/restore", { code: game.code });
    if (!r.ok) return showError((await r.json().catch(() => ({}))).detail || "Couldn't restore that game");
    clearErrors();
    enterRoom((await r.json()).code);
  } else if (choice === "cancel") {
    await savedPost("/api/saved/decline", { code: game.code });
    clearErrors();
    $("create").click(); // asks for their name first if it isn't filled in
  }
}

$("copy-link").onclick = async () => {
  const url = `${location.origin}/g/${state.code}`;
  try {
    await navigator.clipboard.writeText(url);
    $("copied").textContent = "Link copied - paste it to your friends";
  } catch {
    window.prompt("Copy this link and send it to your friends:", url);
  }
};

// ---------- House rules (anyone, any time) ----------

const rulesDialog = $("rules-dialog"), newsDialog = $("news-dialog");
for (const b of document.querySelectorAll(".show-rules")) b.onclick = () => rulesDialog.showModal();
for (const dialog of [rulesDialog, newsDialog]) {
  dialog.querySelector(".rules-close").onclick = () => dialog.close();
  // Clicking the dimmed backdrop (outside the dialog box) closes it too.
  dialog.onclick = (e) => { if (e.target === dialog) dialog.close(); };
}

// What's new, from its own page (changes.html), shown here so nobody has to leave their game.
async function showNews() {
  const body = $("news-body");
  newsDialog.showModal();
  if (body.querySelector(".change")) return; // already loaded
  body.textContent = "Loading...";
  try {
    const page = new DOMParser().parseFromString(await (await fetch("/whats-new")).text(), "text/html");
    const changes = page.querySelectorAll(".change");
    if (!changes.length) throw new Error("nothing there");
    body.replaceChildren(...changes);
    markNewsSeen(body);
  } catch { body.textContent = "Couldn't load what's new. Try again in a moment."; }
}
for (const b of document.querySelectorAll(".show-news")) b.onclick = showNews;

// ---------- Reporting a problem (anyone) ----------

function setReportNote(text) {
  for (const el of document.querySelectorAll(".report-note")) el.textContent = text;
}

for (const b of document.querySelectorAll(".report-bug")) {
  b.onclick = () => {
    const text = window.prompt("What went wrong? Describe what you saw and what you expected. " +
      "The whole game is saved along with it so it can be looked into.");
    if (!text || !text.trim()) return;
    const g = state && state.game;
    // What this page knew at the time, in case it differs from the server.
    const client = {
      phase: state && state.phase,
      seat: state && state.you.seat,
      turn_seq: g ? g.turn_seq : null,
      hand: g ? g.hand.map((c) => c.label) : null,
      laid: g ? g.laid : null,
      selection: { card: sel.card, swapFrom: sel.swapFrom, splitPeg: sel.splitPeg,
        segments: sel.seven ? sel.seven.segments : null, msg: sel.msg, pending: sel.pending },
      error: $("table-error").textContent || $("lobby-error").textContent || null,
      seats: layout && g ? Object.fromEntries(COLORS.map((c) => {
        const side = sideOf(c), r = $(`seat-${side}`).getBoundingClientRect();
        return [c, `${side} ${Math.round(r.width)}x${Math.round(r.height)}`];
      })) : null,
      browser: navigator.userAgent,
      screen: `${window.innerWidth}x${window.innerHeight}`,
    };
    send({ type: "report", description: text.trim(), client });
    setReportNote("Sending report...");
  };
}
