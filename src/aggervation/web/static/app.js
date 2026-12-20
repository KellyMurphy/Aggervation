// Aggravation online: home -> waiting room -> game, all driven by state pushed from the server.

// The seats in turn order: set from the board being played (4 or 6 players, see useLayout).
let COLORS = ["RED", "GREEN", "BLUE", "YELLOW"];
const HEX = { RED: "#ed1c24", GREEN: "#009d48", ORANGE: "#f7941d", BLUE: "#034ea2", YELLOW: "#ffd400", PURPLE: "#7f3f98" };
const RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"];
const SVGNS = "http://www.w3.org/2000/svg";
const HOLE_R = 15, PEG_R = 12, RING_R = 21;

const $ = (id) => document.getElementById(id);
const title = (s) => s.charAt(0) + s.slice(1).toLowerCase();
const key = (color, num) => `${color}:${num}`;

function lighten(hex, amount = 0.4) {
  const n = parseInt(hex.slice(1), 16);
  const ch = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v + (255 - v) * amount));
  return `rgb(${ch.join(",")})`;
}

// Player colours as ink on the paper score pads (yellow on cream needs a lot more depth).
function darken(hex, amount = 0.3) {
  const n = parseInt(hex.slice(1), 16);
  const k = 1 - (hex === HEX.YELLOW ? Math.max(amount, 0.42) : amount);
  const ch = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * k));
  return `rgb(${ch.join(",")})`;
}

// A random id kept in this browser, so refreshing the page rejoins the same seat.
const token = localStorage.aggToken || (localStorage.aggToken = Array.from(
  crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""));

let layout = null;   // hole positions from the server, for this game's board
const layouts = {};  // both boards' layouts, by number of players

// Switch to the 4- or 6-player board (the host can change it in the waiting room).
function useLayout(seats) {
  const next = layouts[seats] || layouts[4];
  if (next === layout) return;
  stopMoveAnimation();
  layout = next;
  COLORS = layout.order;
  boardBuilt = false;
}
let state = null;    // latest state from the server
let ws = null;
let code = null;
let lastSeq = null;
let lastHandKey = null; // which hand (deal and hand number) the page last showed
let sel = freshSel();
let boardBuilt = false;
let reviewEnds = 0;  // when the pause to look over the last hand's cards ends (ms)
let reviewTimer = null;

function freshSel(msg = "") {
  // seven: the server's answer for a 7 being chosen (board so far + what can happen next).
  // as: what a joker is being played as. swapFrom: [color, peg number].
  return { card: null, as: null, swapFrom: null, seven: null, splitPeg: null, msg, pending: false, loading: false };
}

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
  const id = !code ? "home-error" : state?.phase === "lobby" ? "lobby-error" : "table-error";
  $(id).textContent = msg;
}

function clearErrors() {
  for (const id of ["home-error", "lobby-error", "table-error"]) $(id).textContent = "";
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

// ---------- Connection ----------

function enterRoom(c) {
  code = c;
  history.replaceState(null, "", `/g/${c}`);
  connect();
}

function leaveRoom(message) {
  code = null;
  resetChat();
  $("elsewhere").classList.add("hidden");
  state = null;
  $("confirm-dialog").close("dismiss"); // a question about this room no longer applies
  if (ws) ws.close();
  history.replaceState(null, "", "/");
  showScreen("home");
  if (message) showError(message);
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const name = encodeURIComponent(localStorage.aggName || "");
  const sock = new WebSocket(`${proto}://${location.host}/ws/${code}?token=${token}&name=${name}`);
  ws = sock;
  sock.onopen = () => ping(sock);
  sock.onmessage = (ev) => {
    clearTimeout(pongTimer); // heard from the server, so the connection is alive
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") onState(msg);
    else if (msg.type === "seven") onSeven(msg);
    else if (msg.type === "chat") onChat(msg);
    else if (msg.type === "chat_error") $("chat-error").textContent = msg.message;
    else if (msg.type === "reported") setReportNote(`Thanks! Your report was saved (${msg.id}).`);
    else if (msg.type === "error") {
      if (msg.fatal) {
        const gone = code;
        leaveRoom(msg.message);
        if (msg.saved) offerSaved(gone); // it timed out partway: ask if they want it back
      }
      else { sel = freshSel(); showError(msg.message); if (state) render(); }
    }
  };
  sock.onclose = (ev) => {
    if (!code || ws !== sock) return;
    // Opened in another tab (same player): leave that tab to it, or the two would keep taking turns.
    if (ev.code === 4001) $("elsewhere").classList.remove("hidden");
    else lostConnection();
  };
}

// A connection can die without onclose ever firing (a phone asleep, a wifi change, a proxy
// dropping it), which left the page looking frozen. So ping now and then, and treat no answer
// as a lost connection. Only a missing answer counts, not time since the last message, because
// browsers slow timers in background tabs.
const PING_EVERY = 15000, PONG_WAIT = 8000;
let pongTimer = null;

function ping(sock) {
  if (ws !== sock || !code || sock.readyState !== WebSocket.OPEN) return;
  sock.send(JSON.stringify({ type: "ping" }));
  clearTimeout(pongTimer);
  pongTimer = setTimeout(() => { if (ws === sock && code) lostConnection(); }, PONG_WAIT);
}
setInterval(() => { if (ws) ping(ws); }, PING_EVERY);
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && ws) ping(ws); // check right away on coming back
});

// Lost the connection: reload the page as soon as the server answers again (it may be
// restarting). A fresh page rejoins from the /g/<code> URL and keeps its seat, and it can't
// be left showing a stale table the way a quiet reconnect could.
let reloading = false;
async function lostConnection() {
  if (reloading) return;
  reloading = true;
  clearTimeout(pongTimer);
  $("connection-lost").classList.remove("hidden");
  for (;;) {
    try {
      if ((await fetch("/api/version", { cache: "no-store" })).ok) { location.reload(); return; }
    } catch { /* still down */ }
    await new Promise((r) => setTimeout(r, 2000));
  }
}

$("play-here").onclick = () => {
  $("elsewhere").classList.add("hidden");
  if (code) connect();
};

// False if it couldn't be sent (not connected right now).
function send(obj) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  ws.send(JSON.stringify(obj));
  return true;
}

function onSeven(m) {
  if (!state || !state.game || sel.card !== m.card || state.game.turn_seq !== m.turn_seq) return;
  sel.seven = m;
  sel.loading = false;
  sel.splitPeg = null;
  if (m.left === 0) {
    finishSeven();
    return;
  }
  sel.msg = promptFor();
  render();
}

// This page's own version: the server links app.js as /static/app.js?v=<version> (freshness.py).
// Taken from that, not from the first update, so a page left open across an update still
// notices once it joins a game. (null only if the page wasn't served that way.)
let pageVersion = new URL(import.meta.url).searchParams.get("v");

// A page not in a game gets no updates, so check when it's looked at again.
async function checkVersion() {
  try {
    const { version } = await (await fetch("/api/version", { cache: "no-store" })).json();
    if (pageVersion && version && version !== pageVersion) location.reload();
  } catch { /* the server may be restarting; the next look will check again */ }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && !code) checkVersion();
});

// Players who folded after the last play, held back until that play's pegs have moved:
// they keep their cards (as they were before the play) and aren't marked folded until then.
// {colors: Set, players: {color: previous player info}, myHand: [cards], timer}
let heldFolds = null;

function releaseFolds() {
  if (!heldFolds) return;
  const h = heldFolds;
  heldFolds = null;
  clearTimeout(h.timer);
  h.colors.forEach(showFolded);
}

function onState(s) {
  releaseFolds(); // a new update before the last move finished showing: announce its folds now
  const prevSeq = lastSeq;
  const prevPhase = state ? state.phase : null;
  const prevGame = state && state.game;
  // The server was updated since this page loaded: reload to get the new page (you keep your seat).
  if (s.version) {
    if (pageVersion === null) pageVersion = s.version;
    else if (s.version !== pageVersion) { location.reload(); return; }
  }
  state = s;
  useLayout(s.seat_count || 4);
  const seq = s.game ? s.game.turn_seq : null;
  if (seq !== lastSeq) {
    sel = freshSel();
    lastSeq = seq;
    clearErrors();
  }
  // Show the play that just happened (not old ones, e.g. after a refresh or reconnect).
  const fresh = prevSeq !== null && seq === prevSeq + 1 && s.game;
  const moveMs = fresh && s.game.paths && s.game.paths.length ? startMoveAnimation(s.game.paths) || 0 : 0;
  // The game was just won (not a refresh onto the end screen): celebrate once the last peg lands.
  if (prevPhase === "playing" && s.phase === "over" && s.game.winners.length) {
    const winners = s.game.winners.slice();
    setTimeout(() => celebrate(winners), moveMs + 150);
  }
  noteNewBlockers(s.game, fresh);
  if (fresh && s.game.jacked) showJacked(s.game.jacked);
  // A new hand dealt while watching (not on loading the page): show the cards going round,
  // then announce anyone who couldn't play them.
  // Coming from the lobby counts: the game's first deal is shown too.
  const handKey = s.game ? `${s.game.deal}/${s.game.hand_number}` : "lobby";
  const fromLobby = lastHandKey === "lobby" && s.game;
  const newHand = s.game && lastHandKey !== null && handKey !== lastHandKey && (fresh || fromLobby);
  lastHandKey = handKey;
  const folds = (fresh || fromLobby) && s.game.folded ? s.game.folded.slice() : [];
  if (newHand) startDeal(s.game, () => folds.forEach(showFolded));
  else if (folds.length && moveMs && prevGame) {
    // Fold only once the pegs have finished moving.
    const prevLaid = prevGame.laid && prevGame.laid.color === s.you.seat ? prevGame.laid.index : null;
    heldFolds = {
      colors: new Set(folds),
      players: prevGame.players,
      myHand: (prevGame.hand || []).filter((_, i) => i !== prevLaid),
      timer: setTimeout(() => { releaseFolds(); if (state) render(); }, moveMs),
    };
  } else folds.forEach(showFolded);
  const review = s.game && s.game.review;
  reviewEnds = review ? Date.now() + review.seconds * 1000 : 0;
  clearInterval(reviewTimer);
  if (review) reviewTimer = setInterval(() => { if (state) render(); }, 500);
  render();
}

// The card I laid this turn. Card laid is card played: once laid it's mine to play, so
// the selection always comes back to it (after Esc, an error, or a page refresh).
function myLaid() {
  const g = state.game;
  return g && g.laid && g.laid.color === state.you.seat ? g.laid.index : null;
}

function syncLaid() {
  const laid = myLaid();
  if (laid === null || !myTurn() || sel.card === laid) return;
  sel = freshSel(sel.msg);
  sel.card = laid;
  if (cardRank() === "7") requestSeven([]);
  sel.msg = promptFor();
}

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

const rulesDialog = $("rules-dialog");
for (const b of document.querySelectorAll(".show-rules")) b.onclick = () => rulesDialog.showModal();
rulesDialog.querySelector(".rules-close").onclick = () => rulesDialog.close();
// Clicking the dimmed backdrop (outside the dialog box) closes it too.
rulesDialog.onclick = (e) => { if (e.target === rulesDialog) rulesDialog.close(); };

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

function myTurn() {
  const g = state.game;
  return state.phase === "playing" && g && !g.review && !dealing && state.you.seat === g.current;
}

// A player as named in messages: "You", a person's name, or their colour for a computer.
function whoIs(color) {
  if (state.you.seat === color) return "You";
  const seat = state.seats[color];
  return seat && seat.kind === "human" && seat.name ? seat.name : title(color);
}

function seatName(color) {
  const seat = state.seats[color];
  if (state.you.seat === color) return "You";
  return seat.name || title(color);
}

function renderTable() {
  const s = state, g = s.game;
  if (!boardBuilt) buildBoard();
  // First, so the board below knows a laid card is selected (its pegs become clickable at once).
  syncLaid();
  applyRotation();
  drawPieces();
  $("table-code").textContent = s.code;
  document.documentElement.style.setProperty("--me", s.you.seat ? HEX[s.you.seat] : "#fff");

  // Turn line
  let turn;
  if (s.phase === "over") turn = "Game over";
  else if (g.review) {
    const secs = Math.max(0, Math.ceil((reviewEnds - Date.now()) / 1000));
    turn = `Hand over - next hand in ${secs}s`;
  }
  else if (dealing) turn = `${seatName(g.dealer)} ${g.dealer === s.you.seat ? "are" : "is"} dealing`;
  else if (myTurn()) turn = "Your turn";
  else {
    const seat = s.seats[g.current];
    turn = `${seatName(g.current)}'s turn` + (seat.kind === "computer" ? " (computer)" : "") +
      (seat.kind === "human" && !seat.connected ? " (disconnected)" : "");
  }
  if (g.control !== g.current && s.phase === "playing" && !g.review) turn += ` - moving ${pegsOf(g.controls)}`;
  $("turn").textContent = turn;
  $("turn").style.color = g.review ? "" : darken(HEX[g.current], 0.15);

  renderSeats();

  // Prompt
  const mine = myTurn();
  let prompt = "";
  if (g.review) prompt = "Have a look at the cards everyone played.";
  else if (mine) {
    prompt = g.skip_pending
      ? `Jacked${g.skip_by ? ` by ${whoIs(g.skip_by)}` : ""}! Pick a card to lay without moving.`
      : sel.msg || "Pick a card to lay - card laid is card played!";
  }
  else if (!s.you.seat && s.phase === "playing") prompt = "You're watching this game.";
  $("prompt").textContent = prompt;
  renderJokerChoice();

  // Game over
  $("over").classList.toggle("hidden", s.phase !== "over");
  if (s.phase === "over") {
    const names = g.winners.map((c) => `${seatName(c)} (${title(c)})`).join(" & ");
    $("winner").textContent = `${names} ${g.winners.length > 1 ? "win" : "wins"}!`;
    $("winner").style.color = darken(HEX[g.winners[0]], 0.15);
    $("again").classList.toggle("hidden", !s.you.host);
    $("to-lobby").classList.toggle("hidden", !s.you.host);
    $("quit-game").title = s.you.host ? "Close this game for everyone" : "Leave this game";
    $("again-note").textContent = s.you.host ? "" : "Waiting for the host to play again...";
  }

  // Players
  const players = $("players");
  players.innerHTML = "";
  for (const color of COLORS) {
    const p = g.players[color], seat = s.seats[color];
    const div = document.createElement("div");
    div.className = "player" + (color === g.current && s.phase === "playing" ? " current" : "");
    seatStyle(div, color);
    const lines = [];
    const held = heldFold(color);
    const cardCount = held ? held.cards : p.cards;
    let status = p.folded && !held ? "folded" : `${cardCount} card${cardCount === 1 ? "" : "s"}`;
    if (g.winners.includes(color)) status = "winner!";
    else if (p.all_home) status += ", all home";
    if (g.dealer === color) status += ", dealer";
    lines.push(status);
    if (p.partner) {
      const team = p.team || [p.partner];
      lines.push(p.control !== color ? `moving ${pegsOf(p.controls || [p.control])}`
        : `${team.length > 1 ? "team" : "partner"}: ${team.map(title).join(" & ")}`);
    }
    if (seat.kind === "human" && !seat.connected) lines.push("disconnected");
    div.innerHTML = `<div class="pname"></div>` + lines.map(() => '<div class="pstat"></div>').join("");
    div.querySelector(".pname").textContent =
      `${title(color)}: ${seat.kind === "computer" ? "Computer" : seatName(color)}`;
    div.querySelectorAll(".pstat").forEach((el, i) => { el.textContent = lines[i]; });
    players.appendChild(div);
  }

  // Log, newest first
  const log = $("log");
  log.innerHTML = "";
  for (const line of g.log.slice().reverse()) {
    const li = document.createElement("li");
    li.textContent = line;
    log.appendChild(li);
  }
}

// Whose pegs a player is moving: one teammate's, or (on a team of 3) either one's.
function pegsOf(colors) {
  return colors.length > 1 ? `${colors.map(title).join(" or ")}'s pegs` : `${title(colors[0])}'s pegs`;
}

// ---------- Each player's cards, on their side of the board ----------

const SIDES_4 = ["top", "left", "right", "bottom"];
const SIDES_6 = ["top", "top-left", "top-right", "bottom-left", "bottom-right", "bottom"];

// Which side of the (turned) board a colour's home row is on. Six players sit round a hexagon:
// bottom, bottom-left, top-left, top, top-right, bottom-right.
function sideOf(color) {
  const [w, h] = layout.viewbox;
  const home = layout.players[color].home;
  const x = home.reduce((t, p) => t + p[0], 0) / home.length - w / 2;
  const y = home.reduce((t, p) => t + p[1], 0) / home.length - h / 2;
  const a = rotation * Math.PI / 180;
  const rx = x * Math.cos(a) - y * Math.sin(a), ry = x * Math.sin(a) + y * Math.cos(a);
  if (COLORS.length === 6) {
    const deg = (Math.atan2(ry, rx) * 180 / Math.PI + 360) % 360; // 90 = straight down
    return ["bottom-right", "bottom", "bottom-left", "top-left", "top", "top-right"][Math.round((deg - 30) / 60 + 6) % 6];
  }
  if (Math.abs(rx) > Math.abs(ry)) return rx > 0 ? "right" : "left";
  return ry > 0 ? "bottom" : "top";
}

// Show only the card areas this table uses (four sides, or six round the hexagon).
function showSeatAreas() {
  const used = COLORS.length === 6 ? SIDES_6 : SIDES_4;
  for (const side of new Set([...SIDES_4, ...SIDES_6])) $(`seat-${side}`).classList.toggle("hidden", !used.includes(side));
  $("board-area").classList.toggle("six", COLORS.length === 6);
}

function cardEl(card, cls = "") {
  const b = document.createElement("button");
  b.className = `playing-card ${cls}` + (card && (card.suit === "H" || card.suit === "D" || card.suit === "R") ? " red-suit" : "")
    + (card && card.rank === "JOKER" ? " joker" : "");
  if (card) b.textContent = card.label;
  else b.classList.add("card-back");
  if (cls.includes("small")) b.disabled = true; // other players' and played cards are just for looking at
  return b;
}

// What a player held before the last play, while their fold waits for its pegs to move.
function heldFold(color) {
  return heldFolds && heldFolds.colors.has(color) ? heldFolds.players[color] : null;
}

function renderSeats() {
  const s = state, g = s.game, review = g.review;
  showSeatAreas();
  for (const color of COLORS) {
    const el = $(`seat-${sideOf(color)}`);
    const p = g.players[color], seat = s.seats[color];
    el.innerHTML = "";
    seatStyle(el, color);
    el.classList.toggle("current", !review && s.phase === "playing" && color === g.current);

    const label = document.createElement("div");
    label.className = "seat-label";
    const who = seat.kind === "computer" ? "Computer" : seatName(color);
    const tags = [];
    const held = !review && heldFold(color);
    const folded = review ? review.folded.includes(color) : p.folded && !held;
    if (folded) tags.push("folded");
    if (g.dealer === color) tags.push("dealer");
    if (seat.kind === "human" && !seat.connected) tags.push("away");
    label.textContent = `${title(color)}: ${who}`;
    if (tags.length) {
      const t = document.createElement("span");
      t.className = "tag";
      t.textContent = ` (${tags.join(", ")})`;
      label.appendChild(t);
    }
    el.appendChild(label);

    const cards = document.createElement("div");
    cards.className = "seat-cards";
    el.appendChild(cards);

    // In hand: mine face up (and clickable on my turn), everyone else's face down.
    // Hidden while everyone looks over the last hand.
    const hand = document.createElement("div");
    hand.className = "hand";
    if (dealing) {
      // Only what's been dealt so far. Someone who'll fold holds theirs until the deal is done.
      const got = dealing.got[color];
      if (color === s.you.seat && !p.folded) renderMyHand(hand, Math.min(got, g.hand.length));
      else for (let i = 0; i < (p.folded ? got : Math.min(got, p.face_down)); i++) {
        hand.appendChild(cardEl(null, "small"));
      }
    } else if (held) {
      // About to fold: their cards stay in hand until the last move has been shown.
      if (color === s.you.seat) for (const c of heldFolds.myHand) {
        const b = cardEl(c);
        b.disabled = true;
        hand.appendChild(b);
      }
      else for (let i = 0; i < held.face_down; i++) hand.appendChild(cardEl(null, "small"));
    } else if (!review) {
      if (color === s.you.seat) renderMyHand(hand);
      else for (let i = 0; i < p.face_down; i++) hand.appendChild(cardEl(null, "small"));
    }
    if (hand.childElementCount) cards.appendChild(hand);

    // Laid this hand, face up for all to see; the card just laid (move still to come) glows.
    const played = document.createElement("div");
    played.className = "played";
    played.title = "Cards played this hand";
    const laidCards = review ? review.played[color] : p.played;
    for (const c of laidCards) played.appendChild(cardEl(c, "small"));
    if (!review && g.laid && g.laid.color === color) played.appendChild(cardEl(g.laid.card, "small laid"));
    if (!played.childElementCount) {
      const e = document.createElement("span");
      e.className = "played-empty";
      e.textContent = "played";
      played.appendChild(e);
    }
    cards.appendChild(played);
  }
}

function renderMyHand(hand, upTo = Infinity) {
  const g = state.game, mine = myTurn(), laid = myLaid();
  g.hand.forEach((card, i) => {
    if (i === laid || i >= upTo) return; // laid: it's face up with the played cards now
    const b = cardEl(card);
    if (mine && laid === null) {
      const playable = g.skip_pending || g.playable[i];
      b.classList.add(playable ? "playable" : "dim");
      if (!playable) b.title = whyNot(i);
      b.onclick = () => clickCard(i);
    } else if (mine) {
      b.classList.add("dim", "locked");
      b.onclick = () => clickCard(i);
    } else {
      b.disabled = true;
    }
    hand.appendChild(b);
  });
}

// ---------- Board ----------

const board = $("board");
let gPegs, gAnim, gMarkers, root;
let rotation = 0;
let boardTitle = null;

// Degrees to turn the board so ``color``'s home row is at the bottom.
function rotationFor(color) {
  if (!color) return 0;
  const [w, h] = layout.viewbox;
  const home = layout.players[color].home;
  const dx = home.reduce((t, p) => t + p[0], 0) / home.length - w / 2;
  const dy = home.reduce((t, p) => t + p[1], 0) / home.length - h / 2;
  const angle = Math.atan2(dy, dx) * 180 / Math.PI; // 90 = pointing down
  const step = 360 / COLORS.length; // homes are this far apart round the board
  return Math.round((90 - angle) / step) * step;
}

function applyRotation() {
  const [w, h] = layout.viewbox;
  rotation = rotationFor(state.you.seat);
  root.setAttribute("transform", `rotate(${rotation} ${w / 2} ${h / 2})`);
  // The name turns back the other way, so it always reads the right way up.
  if (boardTitle) boardTitle.setAttribute("transform", `rotate(${-rotation} ${w / 2} ${h / 2})`);
}

// The board's wood: muted grain from stretched noise, wavered a little, on a warm gradient. Drawn as an
// image (one picture, made once) rather than a live filter, so moving pegs don't make it redraw.
function woodImage(w, h) {
  const r = Math.min(w, h) / 2;
  let src = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
    <defs>
      <radialGradient id="tone" cx="45%" cy="40%" r="65%">
        <stop offset="0" stop-color="#d9b07f"/><stop offset="0.7" stop-color="#c49a6c"/>
        <stop offset="1" stop-color="#b68c60"/>
      </radialGradient>
      <filter id="grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency="0.0022 0.065" numOctaves="4" seed="11" result="lines"/>
        <feTurbulence type="fractalNoise" baseFrequency="0.006" numOctaves="2" seed="4" result="warp"/>
        <feDisplacementMap in="lines" in2="warp" scale="45" xChannelSelector="R" yChannelSelector="G" result="wavy"/>
        <feColorMatrix in="wavy" type="matrix"
          values="0 0 0 0 0.45  0 0 0 0 0.29  0 0 0 0 0.16  0.9 0 0 0 -0.33" result="dark"/>
        <feComposite in="dark" in2="SourceGraphic" operator="in" result="streaks"/>
        <feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="streaks"/></feMerge>
      </filter>
    </defs>
    <circle cx="${w / 2}" cy="${h / 2}" r="${r - 5}" fill="url(#tone)" filter="url(#grain)"/>
    <circle cx="${w / 2}" cy="${h / 2}" r="${r - 5}" fill="none" stroke="#6b4423" stroke-width="10"/>
  </svg>`;
  if (document.documentElement.dataset.theme === "lakeside") {
    src = src.replaceAll("#d9b07f", "#a17048").replaceAll("#c49a6c", "#855432")
      .replaceAll("#b68c60", "#51311f").replaceAll("#6b4423", "#38251b")
      .replace("0.9 0 0 0 -0.33", "0.55 0 0 0 -0.23");
  }
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(src);
}

function svg(tag, attrs, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

// Decoration only: preserve every original hole and keep the engraving upright for each seat.
function decorateLakesideBoard() {
  const defs = svg("defs", {}, root);
  defs.innerHTML = `
    <radialGradient id="recess" cx="60%" cy="85%">
      <stop stop-color="#4b3020"/><stop offset=".65" stop-color="#281a13"/>
      <stop offset="1" stop-color="#100d0b"/>
    </radialGradient>
    <linearGradient id="rim-light" x1="0" y1="0" x2="1" y2=".4">
      <stop stop-color="#563621"/><stop offset=".6" stop-color="#a57749"/>
      <stop offset="1" stop-color="#f0b265"/>
    </linearGradient>`;
  const [w, h] = layout.viewbox;
  svg("ellipse", { cx: w / 2, cy: h / 2, rx: w / 2 - 13, ry: h / 2 - 13,
    fill: "none", stroke: "url(#rim-light)", "stroke-width": 5 }, root);
  const startColors = Object.fromEntries(COLORS.map((c) => [layout.players[c].start_index, lighten(HEX[c], 0.25)]));
  root.querySelectorAll(":scope > circle").forEach((hole, i) => {
    hole.style.fill = "url(#recess)";
    hole.style.stroke = i < layout.track.length ? "#ba8e60" : hole.getAttribute("stroke");
    hole.style.strokeWidth = i < layout.track.length ? "2.2" : "4";
    if (startColors[i]) {
      hole.style.stroke = startColors[i];
      hole.style.strokeWidth = "6";
    }
  });

  // Counter-rotate the whole engraving with the title so it reads upright from every seat.
  const engraving = svg("g", { "pointer-events": "none" }, root);
  const title = boardTitle;
  engraving.append(title);
  boardTitle = engraving;
  title.textContent = "Aggravation";
  // The drawing below was laid out for the 4-player board's centre (625, 625); move it to this one's.
  const shift = w / 2 - 625;
  title.setAttribute("y", String(480 + shift));
  Object.assign(title.style, { fontFamily: "Georgia,serif", fontSize: "66px",
    fill: "#301f16", stroke: "#d6a571", strokeOpacity: ".5" });
  const moved = svg("g", { transform: `translate(${shift} ${shift})` }, engraving);
  const art = svg("g", { stroke: "#30231b", "stroke-width": 4, fill: "none", opacity: ".78",
    "stroke-linecap": "round", "stroke-linejoin": "round" }, moved);
  // Decoration stays inside the open center; it adds no playable positions.
  svg("path", { d: "M445 665 Q510 650 568 664 T705 665 T803 657 M470 687 Q535 676 590 687 T768 685 M510 710 Q570 699 622 710 T730 709 M560 730 Q625 721 681 730" }, art);
  for (const [x, y, scale] of [[471, 625, 1], [515, 642, .72], [749, 630, .9], [786, 644, .6]]) {
    const tree = svg("g", { transform: `translate(${x} ${y}) scale(${scale})` }, art);
    svg("path", { d: "M0 -110 L-25 -65 H-12 L-36 -30 H-17 L-44 0 H44 L17 -30 H36 L12 -65 H25 Z",
      fill: "#36271d", stroke: "#bd8958", "stroke-width": 1.3 }, tree);
    svg("path", { d: "M0 0 V20" }, tree);
  }
  svg("path", { d: "M553 630 Q623 613 699 632 M573 644 Q624 636 678 646" }, art);
  svg("path", { d: "M604 569 Q621 554 638 569 M638 569 Q655 554 670 569", "stroke-width": 3 }, art);
  svg("text", { x: 625, y: 790, "text-anchor": "middle", fill: "#34251b", stroke: "#b98252",
    "stroke-width": ".5", "font-family": "Georgia,serif", "font-size": 19,
    "letter-spacing": 5 }, moved).textContent = "UP NORTH";
}

function buildBoard() {
  const [w, h] = layout.viewbox;
  board.setAttribute("viewBox", `0 0 ${w} ${h}`);
  board.innerHTML = "";
  // Everything goes in one group so the whole board can be turned (your colour at the bottom).
  root = svg("g", {}, board);
  svg("image", { href: woodImage(w, h), x: 0, y: 0, width: w, height: h }, root);
  // The game's name across the middle of the board (the open space inside the track).
  boardTitle = svg("text", { x: w / 2, y: h / 2, class: "board-title" }, root);
  boardTitle.textContent = "Aggervation";
  const pts = layout.track.map(([x, y]) => `${x},${y}`).join(" ");
  svg("polygon", { points: pts, class: "track-line" }, root);
  const starts = {};
  for (const c of COLORS) starts[layout.players[c].start_index] = c;
  layout.track.forEach(([x, y], i) => {
    // A start spot is a dark hole with a thick ring in the player's colour, as on Up North.
    if (starts[i]) svg("circle", { cx: x, cy: y, r: HOLE_R + 3, fill: "#100d0b",
      stroke: lighten(HEX[starts[i]], 0.25), "stroke-width": 6 }, root);
    else svg("circle", { cx: x, cy: y, r: HOLE_R, class: "hole" }, root);
  });
  for (const c of COLORS) {
    for (const [x, y] of layout.players[c].base) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 2 }, root);
    for (const [x, y] of layout.players[c].home) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 3 }, root);
  }
  if (document.documentElement.dataset.theme === "lakeside") decorateLakesideBoard();
  gPegs = svg("g", {}, root);
  gAnim = svg("g", { "pointer-events": "none" }, root);
  gMarkers = svg("g", {}, root);
  boardBuilt = true;
}

function holeXY(color, zone, index) {
  if (zone === "track") return layout.track[index];
  return layout.players[color][zone][index];
}

// The pegs as the player sees them: with a 7's chosen parts already moved.
function previewPegs() {
  return sel.seven ? sel.seven.pegs : state.game.pegs;
}

function drawPieces() {
  const g = state.game;
  gPegs.innerHTML = "";
  gMarkers.innerHTML = "";
  const selectable = selectableKeys();
  const chosen = new Set();
  if (sel.swapFrom !== null) chosen.add(key(...sel.swapFrom));
  if (sel.splitPeg) chosen.add(key(...sel.splitPeg));
  const last = new Set(g.last_moved.map(([c, n]) => key(c, n)));

  // Gates across the track on both sides of a blocking peg: nothing can pass it either way.
  for (const p of previewPegs()) {
    if (p.blocking && p.zone === "track" && !(moving && moving.keys.has(key(p.color, p.num)))) {
      drawGate(p.color, p.index, gPegs, blockerAge(p));
    }
  }

  for (const p of previewPegs()) {
    const [x, y] = holeXY(p.color, p.zone, p.index);
    const k = key(p.color, p.num);
    if (moving && moving.keys.has(k)) continue; // drawn by the animation until it lands
    if (last.has(k)) svg("circle", { cx: x, cy: y, r: RING_R + 5, class: "ring-last", stroke: HEX[p.color] }, gPegs);
    const peg = svg("circle", { cx: x, cy: y, r: PEG_R, fill: HEX[p.color], class: "peg" }, gPegs);
    if (p.blocking) {
      peg.setAttribute("stroke", "#231f20"); peg.setAttribute("stroke-width", 5);
      svg("title", {}, peg).textContent = `${title(p.color)}'s peg is blocking its start spot: nothing can pass it`;
    }
    svg("circle", { cx: x - 4, cy: y - 4, r: 3, fill: "#fff", "pointer-events": "none" }, gPegs);
    if (chosen.has(k)) svg("circle", { cx: x, cy: y, r: RING_R, class: "ring-chosen" }, gPegs);
    else if (selectable.has(k)) svg("circle", { cx: x, cy: y, r: RING_R, class: "ring-select" }, gPegs);
    if (selectable.has(k) || chosen.has(k)) {
      peg.classList.add("clickable");
      // A bigger invisible target makes pegs easy to tap on phones.
      const hit = svg("circle", { cx: x, cy: y, r: RING_R + 6, fill: "transparent", class: "peg clickable" }, gPegs);
      hit.style.stroke = "none";
      hit.onclick = () => clickPeg(p.color, p.num);
    }
  }

  for (const [steps, seg] of splitOptions()) {
    const [x, y] = holeXY(seg.color, seg.dest.zone, seg.dest.index);
    const m = svg("g", { class: steps < 0 ? "marker back" : "marker" }, gMarkers);
    svg("circle", { cx: x, cy: y, r: RING_R, stroke: HEX[seg.color] }, m);
    const t = svg("text", { x, y: y + 6, "text-anchor": "middle", transform: `rotate(${-rotation} ${x} ${y})` }, m);
    t.textContent = steps < 0 ? `\u2212${-steps}` : steps;
    m.onclick = () => chooseSteps(steps);
  }
}

// ---------- Showing a move: the peg lifts, travels over each hole it passes, and settles ----------

const LIFT_MS = 170, LAND_MS = 170;            // growing / shrinking
const HOP_MS_MAX = 110, HOP_MS_MIN = 55;       // per hole passed
const TRAVEL_MS_MAX = 1100;                    // long moves go quicker per hole
const BUMP_TRAVEL_MS = 380;                    // a peg sent home flies straight there
const SWAP_SLOW = 4 / 3;                       // a 10's swap plays at 3/4 speed, so it's easy to follow
const LIFT_SCALE = 1.5;
let moving = null; // {keys, frame}

// ``legs``: each peg's route, in order. Legs with the same step move together and steps play
// one after another: the parts of a 7 in the order they were chosen, then any peg knocked home.
function startMoveAnimation(legs) {
  stopMoveAnimation();
  if (!layout || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const steps = [...new Set(legs.map((l) => l.step ?? 0))].sort((a, b) => a - b);
  const pegKey = (l) => key(l.color, l.num);
  // Pegs knocked home fly straight there: a leg of just [from, base hole].
  const isBump = (l) => l.path.length === 2 && l.path[1].zone === "base" && l.path[0].zone !== "base";
  // A 10's swap: two pegs going straight to each other's hole at the same time.
  const sameHole = (a, b) => a.zone === b.zone && a.index === b.index;
  const isSwap = (here) => here.length === 2 && here.every((l) => l.path.length === 2) &&
    sameHole(here[0].path[0], here[1].path[1]) && sameHole(here[1].path[0], here[0].path[1]);
  const timed = [];
  let clock = 0;
  for (const st of steps) {
    const here = legs.filter((l) => (l.step ?? 0) === st);
    const hops = Math.max(1, ...here.map((l) => l.path.length - 1));
    const bumpsOnly = here.every(isBump);
    const slow = isSwap(here) ? SWAP_SLOW : 1;
    const hopMs = slow * (bumpsOnly ? BUMP_TRAVEL_MS : Math.max(HOP_MS_MIN, Math.min(HOP_MS_MAX, TRAVEL_MS_MAX / hops)));
    const liftMs = slow * LIFT_MS, landMs = slow * LAND_MS;
    for (const l of here) {
      const pts = l.path.map((h) => holeXY(l.color, h.zone, h.index));
      timed.push({ l, pts, start: clock, hopMs, liftMs, landMs, end: clock + liftMs + (pts.length - 1) * hopMs + landMs });
    }
    clock += liftMs + hops * hopMs + landMs;
  }
  // One drawn peg per peg, however many legs it has (a 7 can move the same peg twice).
  const pegs = new Map();
  for (const t of timed) {
    const k = pegKey(t.l);
    if (!pegs.has(k)) {
      const g = svg("g", {}, gAnim);
      svg("circle", { cx: 0, cy: 3, r: PEG_R, fill: "#0005" }, g); // shadow, to look lifted
      svg("circle", { cx: 0, cy: 0, r: PEG_R, fill: HEX[t.l.color], class: "peg" }, g);
      svg("circle", { cx: -4, cy: -4, r: 3, fill: "#fff" }, g);
      pegs.set(k, { g, legs: [] });
    }
    pegs.get(k).legs.push(t);
  }
  const total = clock;
  moving = { keys: new Set(pegs.keys()), frame: 0 };
  const t0 = performance.now();
  const ease = (x) => x * x * (3 - 2 * x);

  const place = (g, t, local) => {
    const travel = (t.pts.length - 1) * t.hopMs;
    let scale, at;
    if (local <= 0) { scale = 1; at = 0; }
    else if (local < t.liftMs) { scale = 1 + (LIFT_SCALE - 1) * ease(local / t.liftMs); at = 0; }
    else if (local < t.liftMs + travel) { scale = LIFT_SCALE; at = (local - t.liftMs) / t.hopMs; }
    else { scale = LIFT_SCALE - (LIFT_SCALE - 1) * ease(Math.min(1, (local - t.liftMs - travel) / t.landMs)); at = t.pts.length - 1; }
    const i = Math.max(0, Math.min(Math.floor(at), t.pts.length - 2)), f = Math.min(1, at - i);
    const [ax, ay] = t.pts[i], [bx, by] = t.pts[i + 1] || t.pts[i];
    const k = t.pts.length > 1 ? ease(f) : 0;
    g.setAttribute("transform", `translate(${ax + (bx - ax) * k} ${ay + (by - ay) * k}) scale(${scale})`);
    g.firstChild.setAttribute("cy", 3 + (scale - 1) * 10); // the shadow drops away as it lifts
  };

  const step = (now) => {
    const elapsed = now - t0;
    for (const { g, legs: mine } of pegs.values()) {
      // The leg under way (or the last one finished); before its first leg the peg waits where it was.
      const t = [...mine].reverse().find((x) => x.start <= elapsed) || mine[0];
      place(g, t, elapsed - t.start);
    }
    if (elapsed < total) moving.frame = requestAnimationFrame(step);
    else { stopMoveAnimation(); render(); }
  };
  moving.frame = requestAnimationFrame(step);
  return total;
}

function stopMoveAnimation() {
  if (moving) cancelAnimationFrame(moving.frame);
  moving = null;
  if (gAnim) gAnim.innerHTML = "";
}

// ---------- Blocking pegs: a gate on each side, flashing when it first appears ----------

const GATE_HALF = 17;        // half the bar's length, across the track
const GATE_FLASH_MS = 2600;  // how long a new gate flashes
const blockerSince = new Map(); // peg key -> when it started blocking (this page saw it)

function noteNewBlockers(g, fresh) {
  if (!g) return;
  const now = new Set(g.pegs.filter((p) => p.blocking).map((p) => key(p.color, p.num)));
  for (const k of [...blockerSince.keys()]) if (!now.has(k)) blockerSince.delete(k);
  for (const k of now) {
    // Only flash for a peg that just came out; on first load gates simply show.
    if (!blockerSince.has(k)) blockerSince.set(k, fresh ? performance.now() : -Infinity);
  }
}

function blockerAge(p) {
  const t = blockerSince.get(key(p.color, p.num));
  return t === undefined ? Infinity : performance.now() - t;
}

function drawGate(color, index, parent, age) {
  const n = layout.track.length;
  const [cx, cy] = layout.track[index];
  const g = svg("g", { class: "gate" }, parent);
  for (const side of [-1, 1]) {
    const [nx, ny] = layout.track[(index + side + n) % n];
    // Halfway to the next hole, across the line of the track.
    const mx = (cx + nx) / 2, my = (cy + ny) / 2;
    const len = Math.hypot(nx - cx, ny - cy) || 1;
    const px = -(ny - cy) / len * GATE_HALF, py = (nx - cx) / len * GATE_HALF;
    const line = { x1: mx - px, y1: my - py, x2: mx + px, y2: my + py };
    svg("line", { ...line, class: "gate-edge" }, g);
    svg("line", { ...line, class: "gate-bar", stroke: HEX[color] }, g);
  }
  if (age < GATE_FLASH_MS) {
    g.classList.add("gate-new");
    g.style.animationDelay = `-${Math.round(age)}ms`; // carry on smoothly across redraws
  }
}

// ---------- Winning: confetti in the winners' colours and a bobbing congratulations ----------

const CELEBRATE_MS = 5500;

function celebrate(winners) {
  document.querySelectorAll(".celebrate").forEach((el) => el.remove());
  const names = winners.map((c) => seatName(c));
  const mine = winners.includes(state.you.seat);
  const team = winners.map(title).join(" & ");
  const box = document.createElement("div");
  box.className = "celebrate";
  box.setAttribute("aria-live", "polite");
  const msg = document.createElement("div");
  msg.className = "congrats";
  msg.innerHTML = '<div class="congrats-big"></div><div class="congrats-small"></div>';
  msg.querySelector(".congrats-big").textContent = mine ? "Congratulations!" : `Congratulations, ${team}!`;
  msg.querySelector(".congrats-small").textContent = mine
    ? (winners.length > 1 ? "Your team wins!" : "You win!")
    : `${names.join(" & ")} ${winners.length > 1 ? "win" : "wins"} the game`;
  msg.style.setProperty("--win", HEX[winners[0]]);
  msg.style.setProperty("--win2", HEX[winners[winners.length - 1]]);
  box.appendChild(msg);
  document.body.appendChild(box);
  if (!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) popConfetti(box, winners);
  setTimeout(() => box.remove(), CELEBRATE_MS);
}

function popConfetti(box, winners) {
  const colours = winners.flatMap((c) => [HEX[c], lighten(HEX[c], 0.35)]);
  const w = window.innerWidth, h = window.innerHeight;
  // Two bursts from the bottom corners and one from the middle, aimed up and inwards.
  const bursts = [
    { x: 0, y: h, angle: -60, delay: 0 },
    { x: w, y: h, angle: -120, delay: 0 },
    { x: w / 2, y: h * 0.55, angle: -90, delay: 350, spread: 160 },
  ];
  for (const b of bursts) {
    for (let i = 0; i < 70; i++) {
      const bit = document.createElement("div");
      bit.className = "confetti" + (Math.random() < 0.3 ? " round" : "");
      bit.style.background = colours[i % colours.length];
      bit.style.left = `${b.x}px`;
      bit.style.top = `${b.y}px`;
      const size = 6 + Math.random() * 7;
      bit.style.width = `${size}px`;
      bit.style.height = `${size * (0.4 + Math.random() * 0.6)}px`;
      box.appendChild(bit);
      const angle = ((b.angle + (Math.random() - 0.5) * (b.spread || 50)) * Math.PI) / 180;
      const speed = (0.45 + Math.random() * 0.55) * h;
      const dx = Math.cos(angle) * speed, dy = Math.sin(angle) * speed;
      const fall = h * (0.7 + Math.random() * 0.5);
      const spin = (Math.random() - 0.5) * 1440;
      const ms = 2600 + Math.random() * 1800;
      if (!bit.animate) { bit.remove(); continue; }
      bit.animate([
        { transform: "translate(0, 0) rotate(0deg)", opacity: 1 },
        { transform: `translate(${dx * 0.9}px, ${dy}px) rotate(${spin * 0.4}deg)`, opacity: 1, offset: 0.3 },
        { transform: `translate(${dx * 1.2}px, ${dy + fall}px) rotate(${spin}deg)`, opacity: 0 },
      ], { duration: ms, delay: b.delay + Math.random() * 150, easing: "cubic-bezier(.2,.7,.4,1)", fill: "both" })
        .onfinish = () => bit.remove();
    }
  }
}

// ---------- Dealing: one card at a time from the dealer, starting on their left ----------

const DEAL_GAP_MS = 110, DEAL_FLY_MS = 450;
const HAND_SIZES = { 4: [5, 4, 4], 6: [5, 4] }; // cards per hand in each deal (see boards.py)
let dealing = null; // {got: {color: cards landed so far}, timers}

function startDeal(g, done) {
  stopDeal();
  const quiet = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const size = HAND_SIZES[COLORS.length][g.hand_number - 1];
  if (quiet || !size || !g.dealer) { done(); return; }
  const first = COLORS.indexOf(g.dealer) + 1;
  const order = [];
  for (let n = 0; n < size; n++) for (let k = 0; k < COLORS.length; k++) order.push(COLORS[(first + k) % COLORS.length]);
  dealing = { got: Object.fromEntries(COLORS.map((c) => [c, 0])), timers: [], cards: [], done };
  order.forEach((color, n) => {
    dealing.timers.push(setTimeout(() => flyDealtCard(g.dealer, color), n * DEAL_GAP_MS));
  });
  dealing.timers.push(setTimeout(finishDeal, (order.length - 1) * DEAL_GAP_MS + DEAL_FLY_MS + 50));
}

function flyDealtCard(dealer, color) {
  if (!dealing) return;
  const seatRect = (c) => $(`seat-${sideOf(c)}`).getBoundingClientRect();
  const target = $(`seat-${sideOf(color)}`).querySelector(".seat-cards");
  const from = seatRect(dealer), to = (target || $(`seat-${sideOf(color)}`)).getBoundingClientRect();
  const card = cardEl(null, "small dealt");
  card.style.left = `${from.left + from.width / 2 - 19}px`;
  card.style.top = `${from.top + from.height / 2 - 27}px`;
  document.body.appendChild(card);
  dealing.cards.push(card);
  const dx = to.left + Math.min(to.width, 60) / 2 - (from.left + from.width / 2);
  const dy = to.top + to.height / 2 - (from.top + from.height / 2);
  const spin = (Math.random() - 0.5) * 40;
  const land = () => {
    card.remove();
    if (!dealing) return;
    dealing.got[color]++;
    render();
  };
  if (!card.animate) { land(); return; }
  card.animate([
    { transform: `translate(0, 0) rotate(${spin}deg) scale(0.9)` },
    { transform: `translate(${dx}px, ${dy}px) rotate(0deg) scale(1)` },
  ], { duration: DEAL_FLY_MS, easing: "ease-out", fill: "forwards" }).onfinish = land;
}

function finishDeal() {
  const done = dealing && dealing.done;
  stopDeal();
  render();
  if (done) done();
}

function stopDeal() {
  if (!dealing) return;
  dealing.timers.forEach(clearTimeout);
  dealing.cards.forEach((c) => c.remove());
  dealing = null;
}

// ---------- Announcements ("Jacked by ...", "... folds"): a card zooms out from a seat, then back ----------

const FLY_GROW_MS = 550, FLY_HOLD_MS = 1500, FLY_BACK_MS = 550;
const SUITS = { S: "\u2660", H: "\u2665", D: "\u2666", C: "\u2663" };
let flyQueue = [];

// Lay the flyout over the board, so what it shows is centred on the board rather than the window
// (they differ when the hands and seat panels sit to one side). Only the part of the board that's
// on screen counts, so it's never centred somewhere scrolled out of sight. No board showing (or
// hardly any of it): the whole window.
function fitOverBoard(box) {
  const r = board.getBoundingClientRect();
  const left = Math.max(r.left, 0), top = Math.max(r.top, 0);
  const width = Math.min(r.right, window.innerWidth) - left;
  const height = Math.min(r.bottom, window.innerHeight) - top;
  Object.assign(box.style, width > 200 && height > 200
    ? { inset: "auto", left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px` }
    : { inset: "0", left: "", top: "", width: "", height: "" });
}

// Several can come at once (a jacked player lays a card, then the next player folds): one at a time.
function announce(fly) {
  flyQueue.push(fly);
  if (flyQueue.length === 1) showFlyout(fly);
}

function nextFlyout() {
  flyQueue.shift();
  if (flyQueue.length) showFlyout(flyQueue[0]);
  else $("flyout")?.classList.add("hidden");
}

function showJacked(j) {
  if (!j.by || !j.jack) return;
  const by = j.by === state.you.seat ? "you" : whoIs(j.by);
  const suit = j.jack.slice(-1);
  announce({
    from: j.by,
    text: state.you.seat === j.color ? `Jacked by ${by}` : `${whoIs(j.color)} jacked by ${by}`,
    card: `J${SUITS[suit] || ""}`,
    red: "HD".includes(suit),
  });
}

function showFolded(color) {
  announce({
    from: color,
    text: state.you.seat === color ? "You have no playable Cards, Folding" : `${whoIs(color)} folds`,
    card: null, // face down: the cards they couldn't play
  });
}

function showFlyout(f) {
  let box = $("flyout");
  if (!box) {
    box = document.createElement("div");
    box.id = "flyout";
    box.setAttribute("role", "status");
    document.body.appendChild(box);
  }
  box.innerHTML = "";
  const card = document.createElement("div");
  card.className = "fly-card" + (f.red ? " red-suit" : "") + (f.card ? "" : " card-back");
  card.textContent = f.card || "";
  const msg = document.createElement("div");
  msg.className = "fly-msg";
  msg.textContent = f.text;
  msg.style.color = lighten(HEX[f.from], 0.35);
  box.append(card, msg);
  box.classList.remove("hidden");
  fitOverBoard(box);

  // From the player's spot at the table to the middle of the board, and back.
  const from = $(`seat-${sideOf(f.from)}`).getBoundingClientRect();
  const to = card.getBoundingClientRect();
  const dx = from.left + from.width / 2 - (to.left + to.width / 2);
  const dy = from.top + from.height / 2 - (to.top + to.height / 2);
  const away = `translate(${dx}px, ${dy}px) scale(0.2)`;
  const total = FLY_GROW_MS + FLY_HOLD_MS + FLY_BACK_MS;
  const quiet = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (card.animate && !quiet) {
    card.animate([
      { transform: away, opacity: 0.3, offset: 0 },
      { transform: "none", opacity: 1, offset: FLY_GROW_MS / total },
      { transform: "none", opacity: 1, offset: (FLY_GROW_MS + FLY_HOLD_MS) / total },
      { transform: away, opacity: 0, offset: 1 },
    ], { duration: total, easing: "ease-in-out", fill: "forwards" });
    msg.animate([
      { opacity: 0, offset: 0 }, { opacity: 0, offset: FLY_GROW_MS / total * 0.6 },
      { opacity: 1, offset: FLY_GROW_MS / total }, { opacity: 1, offset: (FLY_GROW_MS + FLY_HOLD_MS) / total },
      { opacity: 0, offset: Math.min(1, (FLY_GROW_MS + FLY_HOLD_MS + 150) / total) }, { opacity: 0, offset: 1 },
    ], { duration: total, fill: "forwards" });
  }
  clearTimeout(showFlyout.timer);
  showFlyout.timer = setTimeout(nextFlyout, quiet ? 2200 : total);
}

// ---------- Choosing a play: card, then peg(s) ----------

const isJoker = (i) => i !== null && state.game.hand[i] && state.game.hand[i].rank === "JOKER";
// A joker's moves depend on what it's played as (none until that's chosen).
const cardMoves = () => {
  if (sel.card === null) return [];
  if (isJoker(sel.card)) return (sel.as && state.game.joker && state.game.joker[sel.card][sel.as]) || [];
  return state.game.moves[sel.card];
};
const cardRank = () => (isJoker(sel.card) ? sel.as : state.game.hand[sel.card].rank);

// The cards a joker could be played as right now.
function jokerRanks() {
  const g = state.game;
  if (!isJoker(sel.card) || !g.joker || !g.joker[sel.card]) return [];
  return RANKS.filter((r) => r in g.joker[sel.card]);
}

function chooseJoker(rank) {
  if (sel.pending || !isJoker(sel.card)) return;
  sel.as = rank;
  sel.swapFrom = sel.splitPeg = sel.seven = null;
  if (rank === "7") requestSeven([]);
  sel.msg = promptFor();
  render();
}

function renderJokerChoice() {
  const box = $("joker-choice");
  const ranks = myTurn() && !state.game.skip_pending && !sel.pending ? jokerRanks() : [];
  box.classList.toggle("hidden", !ranks.length);
  box.replaceChildren();
  if (!ranks.length) return;
  const label = document.createElement("span");
  label.textContent = "Play the joker as:";
  box.appendChild(label);
  for (const r of ranks) {
    const b = document.createElement("button");
    b.textContent = r;
    b.className = r === sel.as ? "chosen" : "";
    b.onclick = () => chooseJoker(r);
    box.appendChild(b);
  }
}

// A 7 is chosen a piece at a time: any peg, any number of steps, the same peg again,
// until all 7 are used. A moved peg can be clicked to take steps back. The server
// works out what's allowed; using all 7 steps automatically plays the card.
function requestSeven(segments) {
  sel.loading = true;
  const msg = { type: "seven", card: sel.card, segments, turn_seq: state.game.turn_seq };
  if (isJoker(sel.card)) msg.as = sel.as;
  send(msg);
}

function selectableKeys() {
  const set = new Set();
  if (!myTurn() || sel.card === null) return set;
  const g = state.game, moves = cardMoves(), rank = cardRank();
  if (rank === "10") {
    if (sel.swapFrom === null) moves.forEach((m) => set.add(key(m.color, m.peg)));
    else moves.filter((m) => m.color === sel.swapFrom[0] && m.peg === sel.swapFrom[1])
      .forEach((m) => set.add(key(m.target[0], m.target[1])));
    return set;
  }
  if (rank === "7") {
    if (sel.splitPeg || !sel.seven || sel.loading) return set;
    sel.seven.choices.forEach((c) => set.add(key(c.color, c.num)));
    return set;
  }
  moves.forEach((m) => { if (m.peg !== null && m.kind !== "enter") set.add(key(m.color, m.peg)); });
  // Any peg in base can come out (they're all alike).
  for (const m of moves.filter((m) => m.kind === "enter")) {
    g.pegs.filter((p) => p.color === m.color && p.zone === "base").forEach((p) => set.add(key(p.color, p.num)));
  }
  return set;
}

// For the peg chosen in a 7: steps (negative = take back) -> that choice.
function splitOptions() {
  const opts = new Map();
  if (!sel.splitPeg || !sel.seven || !myTurn()) return opts;
  const [c, num] = sel.splitPeg;
  for (const ch of sel.seven.choices) {
    if (ch.color === c && ch.num === num) opts.set(ch.steps, ch);
  }
  return new Map([...opts.entries()].sort((a, b) => a[0] - b[0]));
}

function promptFor() {
  if (sel.card === null) return "";
  if (isJoker(sel.card) && !sel.as) return "Joker: pick the card it plays as";
  const rank = cardRank();
  if (rank === "10") return "10: click your peg to swap";
  if (rank === "7") {
    if (!sel.seven) return "7: ...";
    const left = sel.seven.left;
    if (left === 0) return "Sending...";
    const back = sel.seven.segments.length ? ", or a moved peg to take steps back" : "";
    return `7: click a peg to move (${left} step${left === 1 ? "" : "s"} left)${back}`;
  }
  const label = isJoker(sel.card) ? `Joker as ${rank}` : state.game.hand[sel.card].label;
  return `${label}: click the peg to move`;
}

function sendPlay(card, move, seven = null) {
  // Ignore further clicks until the server answers (a new state, or an error).
  const msg = { type: "play", card, move, turn_seq: state.game.turn_seq };
  if (seven) msg.seven = seven;
  if (isJoker(card)) {
    // A skipped player's joker is laid as a jack, which passes the skip on.
    const as = state.game.skip_pending ? "J" : sel.as;
    if (as) msg.as = as;
  }
  send(msg);
  sel.pending = true;
  sel.msg = "Sending...";
  render();
}

function finishSeven() {
  if (sel.pending || sel.loading || !sel.seven || sel.seven.left !== 0) return;
  sendPlay(sel.card, null, sel.seven.segments);
}

// Why a card in my hand can't be played (a blocking peg in the way, or just no move).
function whyNot(i) {
  const g = state.game, label = g.hand[i].label;
  const by = (g.blocked_by && g.blocked_by[i]) || [];
  if (!by.length) return `${label} can't move right now`;
  const whose = by.map((c) => (c === state.you.seat ? "your" : `${whoIs(c)}'s`));
  const list = whose.length > 1 ? `${whose.slice(0, -1).join(", ")} and ${whose.at(-1)}` : whose[0];
  return `${label} is blocked by ${list} peg${by.length > 1 ? "s" : ""} on ${by.length > 1 ? "their start spots" : "its start spot"}`;
}

function clickCard(i) {
  if (!myTurn() || sel.pending) return;
  const g = state.game;
  if (g.skip_pending) return sendPlay(i, null);
  const laid = myLaid();
  if (laid !== null) {
    if (i !== laid) sel.msg = `Card laid is card played - you have to play your ${g.hand[laid].label}. ${promptFor()}`;
  } else if (!g.playable[i]) {
    sel = freshSel(`${whyNot(i)} - pick another card`);
  } else {
    // Lay it face up for everyone. It can't be taken back; the new state brings it back as selected.
    send({ type: "lay", card: i, turn_seq: g.turn_seq });
    sel = freshSel("Laying it down...");
    sel.pending = true;
  }
  render();
}

function clickPeg(color, num) {
  if (sel.pending || sel.loading) return;
  if (sel.splitPeg && sel.splitPeg[0] === color && sel.splitPeg[1] === num) {
    sel.splitPeg = null;
    sel.msg = promptFor();
    return render();
  }
  if (!selectableKeys().has(key(color, num))) return;
  const g = state.game, moves = cardMoves(), rank = cardRank();
  if (rank === "10") {
    if (sel.swapFrom === null) {
      sel.swapFrom = [color, num];
      sel.msg = "Now click the peg to swap places with";
      return render();
    }
    const [fc, fn] = sel.swapFrom;
    return sendPlay(sel.card, moves.findIndex((m) => m.color === fc && m.peg === fn && m.target[0] === color && m.target[1] === num));
  }
  if (rank === "7") {
    sel.splitPeg = [color, num];
    const steps = [...splitOptions().keys()];
    if (steps.length === 1 && steps[0] > 0) return chooseSteps(steps[0]);
    sel.msg = steps.every((n) => n < 0) ? "Click where to take this peg back to"
      : "Click where this peg goes (or press the number)";
    return render();
  }
  const peg = g.pegs.find((p) => p.color === color && p.num === num);
  const idx = peg.zone === "base"
    ? moves.findIndex((m) => m.kind === "enter" && m.color === color)
    : moves.findIndex((m) => m.color === color && m.peg === num && m.kind !== "enter");
  sendPlay(sel.card, idx);
}

function chooseSteps(steps) {
  if (sel.pending || sel.loading) return;
  const choice = splitOptions().get(steps);
  if (!choice) return;
  sel.splitPeg = null;
  requestSeven(choice.segments);
  render();
}

document.addEventListener("keydown", (e) => {
  if (!state || state.phase !== "playing" || e.target.tagName === "INPUT") return;
  // Esc starts the peg choice over; the laid card stays laid.
  if (e.key === "Escape" && !sel.pending) { sel = freshSel(); render(); }
  const n = parseInt(e.key, 10);
  if (n >= 1 && n <= 9) {
    if (sel.splitPeg) chooseSteps(n);
    else clickCard(n - 1);
  }
});

// ---------- Table chat ----------
// Lines come from the server as {"type": "chat", lines}; on (re)connecting, "earlier" carries
// the whole recent chat. Shown with textContent only: chat is typed by other people.

let chatLastId = 0;
let chatUnread = 0;

function chatOpen() {
  return !$("chat-panel").classList.contains("hidden");
}

function setChatOpen(open) {
  if (!open) setEmojiOpen(false);
  $("chat-panel").classList.toggle("hidden", !open);
  $("chat-toggle").classList.toggle("hidden", open);
  $("chat-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    chatUnread = 0;
    showUnread();
    const box = $("chat-lines");
    box.scrollTop = box.scrollHeight;
    $("chat-input").focus();
  } else $("chat-toggle").focus();
}

function showUnread() {
  $("chat-unread").textContent = chatUnread > 9 ? "9+" : String(chatUnread);
  $("chat-unread").classList.toggle("hidden", chatUnread === 0);
}

function resetChat() {
  chatLastId = 0;
  chatUnread = 0;
  $("chat-lines").replaceChildren();
  $("chat-error").textContent = "";
  showUnread();
}

function onChat(msg) {
  const box = $("chat-lines");
  if (msg.earlier) { box.replaceChildren(); chatLastId = 0; }
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  for (const line of msg.lines) {
    if (line.id <= chatLastId) continue; // already shown (e.g. sent again after a reconnect)
    chatLastId = line.id;
    const li = document.createElement("li");
    const who = document.createElement("b");
    who.textContent = line.name + ": ";
    if (line.color) seatStyle(li, line.color);
    li.append(who, document.createTextNode(line.text));
    li.title = new Date(line.at * 1000).toLocaleTimeString();
    box.append(li);
    if (!msg.earlier && line.name !== state?.you?.name && !chatOpen()) chatUnread++;
  }
  showUnread();
  if (atBottom || msg.earlier) box.scrollTop = box.scrollHeight;
}

// Emoji picker: a few handy ones for the table. (Phone keyboards' emoji work in the box too.)
const EMOJI = [
  "😀", "😂", "🤣", "😅", "😉", "😎", "🤔", "😬", "😱", "😭", "😡", "🤬",
  "😈", "🙄", "😴", "🥳", "👍", "👎", "👏", "🙌", "🙏", "💪", "🤞", "✌️",
  "🔥", "💥", "🎉", "🏆", "❤️", "💔", "🍀", "🎲", "🃏", "⏳", "🍺", "🍕",
];
for (const e of EMOJI) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = e;
  b.onclick = () => {
    const input = $("chat-input");
    const at = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? at;
    if (input.value.length - (end - at) + e.length > input.maxLength) return; // box is full
    input.value = input.value.slice(0, at) + e + input.value.slice(end);
    input.focus();
    input.setSelectionRange(at + e.length, at + e.length);
  };
  $("emoji-grid").append(b);
}

function setEmojiOpen(open) {
  $("emoji-grid").classList.toggle("hidden", !open);
  $("emoji-toggle").setAttribute("aria-expanded", String(open));
}

$("emoji-toggle").onclick = () => setEmojiOpen($("emoji-grid").classList.contains("hidden"));

$("chat-toggle").onclick = () => setChatOpen(true);
$("chat-close").onclick = () => setChatOpen(false);
$("chat-panel").addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  e.stopPropagation();
  if (!$("emoji-grid").classList.contains("hidden")) setEmojiOpen(false);
  else setChatOpen(false);
});
$("chat-form").onsubmit = (e) => {
  e.preventDefault();
  const input = $("chat-input");
  const text = input.value.trim();
  if (!text) return;
  if (!send({ type: "chat", text })) {
    $("chat-error").textContent = $("elsewhere").classList.contains("hidden")
      ? "Not connected right now. Try again in a moment."
      : "This game is open in another tab. Press Play here to chat from this one.";
    return; // keep what they typed
  }
  $("chat-error").textContent = "";
  input.value = "";
  setEmojiOpen(false);
};

// ---------- Start ----------

(async function init() {
  for (const n of [4, 6]) layouts[n] = await (await fetch(`/api/layout?seats=${n}`)).json();
  useLayout(4);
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
