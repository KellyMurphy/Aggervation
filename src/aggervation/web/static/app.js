// Aggravation online: home -> waiting room -> game, all driven by state pushed from the server.

const COLORS = ["RED", "GREEN", "BLUE", "YELLOW"];
const HEX = { RED: "#ed1c24", GREEN: "#009d48", BLUE: "#034ea2", YELLOW: "#ffd400" };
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

// A random id kept in this browser, so refreshing the page rejoins the same seat.
const token = localStorage.aggToken || (localStorage.aggToken = Array.from(
  crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""));

let layout = null;   // hole positions from the server
let state = null;    // latest state from the server
let ws = null;
let code = null;
let lastSeq = null;
let sel = freshSel();
let boardBuilt = false;
let reviewEnds = 0;  // when the pause to look over the last hand's cards ends (ms)
let reviewTimer = null;

function freshSel(msg = "") {
  // seven: the server's answer for a 7 being chosen (board so far + what can happen next).
  return { card: null, swapFrom: null, seven: null, splitPeg: null, msg, pending: false, loading: false };
}

// ---------- Home ----------

$("name").value = localStorage.aggName || "";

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
  state = null;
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
  sock.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") onState(msg);
    else if (msg.type === "seven") onSeven(msg);
    else if (msg.type === "export") onExport(msg);
    else if (msg.type === "reported") setReportNote(`Thanks! Your report was saved (${msg.id}).`);
    else if (msg.type === "error") {
      if (msg.fatal) leaveRoom(msg.message);
      else { sel = freshSel(); showError(msg.message); if (state) render(); }
    }
  };
  sock.onclose = () => {
    if (code && ws === sock) setTimeout(connect, 1500); // reconnect after a dropped connection
  };
}

function send(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj));
}

function onSeven(m) {
  if (!state || !state.game || sel.card !== m.card || state.game.turn_seq !== m.turn_seq) return;
  sel.seven = m;
  sel.loading = false;
  sel.splitPeg = null;
  sel.msg = promptFor();
  render();
}

let pageVersion = null; // the server's version when this page loaded

function onState(s) {
  const prevSeq = lastSeq;
  // The server was updated since this page loaded: reload to get the new page (you keep your seat).
  if (s.version) {
    if (pageVersion === null) pageVersion = s.version;
    else if (s.version !== pageVersion) { location.reload(); return; }
  }
  state = s;
  const seq = s.game ? s.game.turn_seq : null;
  if (seq !== lastSeq) {
    sel = freshSel();
    lastSeq = seq;
    clearErrors();
  }
  // Show the play that just happened (not old ones, e.g. after a refresh or reconnect).
  if (prevSeq !== null && seq === prevSeq + 1 && s.game && s.game.paths && s.game.paths.length) {
    startMoveAnimation(s.game.paths);
  }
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

  $("partners").checked = s.partners;
  $("partners").disabled = !s.you.host;
  $("start").classList.toggle("hidden", !s.you.host);
  const empty = COLORS.filter((c) => s.seats[c].kind === "empty").length;
  $("lobby-note").textContent = s.you.host
    ? (empty ? `Start when everyone's here. ${empty} empty seat${empty > 1 ? "s" : ""} will be played by the computer.` : "Everyone's seated - start when ready.")
    : "Waiting for the host to start the game...";
  showHostTools();
  $("watchers").textContent = s.watchers.length ? `Watching: ${s.watchers.join(", ")}` : "";
}

$("partners").onchange = (e) => send({ type: "partners", on: e.target.checked });
$("start").onclick = () => send({ type: "start" });
$("again").onclick = () => send({ type: "lobby" });
$("copy-link").onclick = async () => {
  const url = `${location.origin}/g/${state.code}`;
  try {
    await navigator.clipboard.writeText(url);
    $("copied").textContent = "Link copied - paste it to your friends";
  } catch {
    window.prompt("Copy this link and send it to your friends:", url);
  }
};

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

// ---------- Host troubleshooting: copy / restore the whole game ----------

function showHostTools() {
  for (const el of document.querySelectorAll(".host-only")) el.classList.toggle("hidden", !state.you.host);
}

$("copy-state").onclick = () => send({ type: "export" });

async function onExport(msg) {
  const text = JSON.stringify(msg.state);
  try {
    await navigator.clipboard.writeText(text);
    $("state-note").textContent = "Game state copied to the clipboard";
  } catch {
    window.prompt("Copy this game state:", text);
  }
}

for (const b of document.querySelectorAll(".restore-state")) {
  b.onclick = () => {
    const text = window.prompt("Paste a copied game state. This replaces the current game for everyone.");
    if (!text || !text.trim()) return;
    let data;
    try { data = JSON.parse(text); } catch { return showError("That isn't a copied game state"); }
    send({ type: "restore", state: data });
    if ($("state-note")) $("state-note").textContent = "";
  };
}

function myTurn() {
  const g = state.game;
  return state.phase === "playing" && g && !g.review && state.you.seat === g.current;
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
  showHostTools();
  document.documentElement.style.setProperty("--me", s.you.seat ? HEX[s.you.seat] : "#fff");

  // Turn line
  let turn;
  if (s.phase === "over") turn = "Game over";
  else if (g.review) {
    const secs = Math.max(0, Math.ceil((reviewEnds - Date.now()) / 1000));
    turn = `Hand over - next hand in ${secs}s`;
  }
  else if (myTurn()) turn = "Your turn";
  else {
    const seat = s.seats[g.current];
    turn = `${seatName(g.current)}'s turn` + (seat.kind === "computer" ? " (computer)" : "") +
      (seat.kind === "human" && !seat.connected ? " (disconnected)" : "");
  }
  if (g.control !== g.current && s.phase === "playing" && !g.review) turn += ` - moving ${title(g.control)}'s pegs`;
  $("turn").textContent = turn;
  $("turn").style.color = g.review ? "#eee" : lighten(HEX[g.current], 0.3);

  renderSeats();

  // Prompt
  const mine = myTurn();
  let prompt = "";
  if (g.review) prompt = "Have a look at the cards everyone played.";
  else if (mine) {
    prompt = g.skip_pending ? "Skipped by a jack! Pick a card to lay without moving."
      : sel.msg || "Pick a card to lay - card laid is card played!";
  }
  else if (!s.you.seat && s.phase === "playing") prompt = "You're watching this game.";
  $("prompt").textContent = prompt;
  $("done").classList.toggle("hidden", !(mine && sel.seven && sel.seven.left === 0 && !sel.pending && !sel.loading));

  // Game over
  $("over").classList.toggle("hidden", s.phase !== "over");
  if (s.phase === "over") {
    const names = g.winners.map((c) => `${seatName(c)} (${title(c)})`).join(" & ");
    $("winner").textContent = `${names} ${g.winners.length > 1 ? "win" : "wins"}!`;
    $("winner").style.color = lighten(HEX[g.winners[0]], 0.2);
    $("again").classList.toggle("hidden", !s.you.host);
    $("again-note").textContent = s.you.host ? "" : "Waiting for the host...";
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
    let status = p.folded ? "folded" : `${p.cards} card${p.cards === 1 ? "" : "s"}`;
    if (g.winners.includes(color)) status = "winner!";
    else if (p.all_home) status += ", all home";
    if (g.dealer === color) status += ", dealer";
    lines.push(status);
    if (p.partner) lines.push(p.control !== color ? `moving ${title(p.control)}'s pegs` : `partner: ${title(p.partner)}`);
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

// ---------- Each player's cards, on their side of the board ----------

// Which side of the (turned) board a colour's home row is on.
function sideOf(color) {
  const [w, h] = layout.viewbox;
  const home = layout.players[color].home;
  const x = home.reduce((t, p) => t + p[0], 0) / home.length - w / 2;
  const y = home.reduce((t, p) => t + p[1], 0) / home.length - h / 2;
  const a = rotation * Math.PI / 180;
  const rx = x * Math.cos(a) - y * Math.sin(a), ry = x * Math.sin(a) + y * Math.cos(a);
  if (Math.abs(rx) > Math.abs(ry)) return rx > 0 ? "right" : "left";
  return ry > 0 ? "bottom" : "top";
}

function cardEl(card, cls = "") {
  const b = document.createElement("button");
  b.className = `playing-card ${cls}` + (card && (card.suit === "H" || card.suit === "D") ? " red-suit" : "");
  if (card) b.textContent = card.label;
  else b.classList.add("card-back");
  if (cls.includes("small")) b.disabled = true; // other players' and played cards are just for looking at
  return b;
}

function renderSeats() {
  const s = state, g = s.game, review = g.review;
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
    const folded = review ? review.folded.includes(color) : p.folded;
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
    if (!review) {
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

function renderMyHand(hand) {
  const g = state.game, mine = myTurn(), laid = myLaid();
  g.hand.forEach((card, i) => {
    if (i === laid) return; // it's face up with the played cards now
    const b = cardEl(card);
    if (mine && laid === null) {
      const playable = g.skip_pending || g.playable[i];
      b.classList.add(playable ? "playable" : "dim");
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

// Degrees to turn the board so ``color``'s home row is at the bottom.
function rotationFor(color) {
  if (!color) return 0;
  const [w, h] = layout.viewbox;
  const home = layout.players[color].home;
  const dx = home.reduce((t, p) => t + p[0], 0) / home.length - w / 2;
  const dy = home.reduce((t, p) => t + p[1], 0) / home.length - h / 2;
  const angle = Math.atan2(dy, dx) * 180 / Math.PI; // 90 = pointing down
  return Math.round((90 - angle) / 90) * 90;
}

function applyRotation() {
  const [w, h] = layout.viewbox;
  rotation = rotationFor(state.you.seat);
  root.setAttribute("transform", `rotate(${rotation} ${w / 2} ${h / 2})`);
}

function svg(tag, attrs, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

function buildBoard() {
  const [w, h] = layout.viewbox;
  board.setAttribute("viewBox", `0 0 ${w} ${h}`);
  board.innerHTML = "";
  // Everything goes in one group so the whole board can be turned (your colour at the bottom).
  root = svg("g", {}, board);
  svg("circle", { cx: w / 2, cy: h / 2, r: Math.min(w, h) / 2, fill: "#c49a6c" }, root);
  const pts = layout.track.map(([x, y]) => `${x},${y}`).join(" ");
  svg("polygon", { points: pts, class: "track-line" }, root);
  const starts = {};
  for (const c of COLORS) starts[layout.players[c].start_index] = c;
  layout.track.forEach(([x, y], i) => {
    if (starts[i]) svg("circle", { cx: x, cy: y, r: HOLE_R + 3, fill: HEX[starts[i]], stroke: "#fff", "stroke-width": 2 }, root);
    else svg("circle", { cx: x, cy: y, r: HOLE_R, class: "hole" }, root);
  });
  for (const c of COLORS) {
    for (const [x, y] of layout.players[c].base) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "none", stroke: HEX[c], "stroke-width": 2 }, root);
    for (const [x, y] of layout.players[c].home) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "none", stroke: HEX[c], "stroke-width": 3 }, root);
  }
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
  if (sel.swapFrom !== null) chosen.add(key(g.control, sel.swapFrom));
  if (sel.splitPeg) chosen.add(key(...sel.splitPeg));
  const last = new Set(g.last_moved.map(([c, n]) => key(c, n)));

  for (const p of previewPegs()) {
    const [x, y] = holeXY(p.color, p.zone, p.index);
    const k = key(p.color, p.num);
    if (moving && moving.keys.has(k)) continue; // drawn by the animation until it lands
    if (last.has(k)) svg("circle", { cx: x, cy: y, r: RING_R + 5, class: "ring-last", stroke: HEX[p.color] }, gPegs);
    const peg = svg("circle", { cx: x, cy: y, r: PEG_R, fill: HEX[p.color], class: "peg" }, gPegs);
    if (p.blocking) { peg.setAttribute("stroke", "#231f20"); peg.setAttribute("stroke-width", 5); }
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
  const timed = [];
  let clock = 0;
  for (const st of steps) {
    const here = legs.filter((l) => (l.step ?? 0) === st);
    const hops = Math.max(1, ...here.map((l) => l.path.length - 1));
    const bumpsOnly = here.every(isBump);
    const hopMs = bumpsOnly ? BUMP_TRAVEL_MS : Math.max(HOP_MS_MIN, Math.min(HOP_MS_MAX, TRAVEL_MS_MAX / hops));
    for (const l of here) {
      const pts = l.path.map((h) => holeXY(l.color, h.zone, h.index));
      timed.push({ l, pts, start: clock, hopMs, end: clock + LIFT_MS + (pts.length - 1) * hopMs + LAND_MS });
    }
    clock += LIFT_MS + hops * hopMs + LAND_MS;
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
    else if (local < LIFT_MS) { scale = 1 + (LIFT_SCALE - 1) * ease(local / LIFT_MS); at = 0; }
    else if (local < LIFT_MS + travel) { scale = LIFT_SCALE; at = (local - LIFT_MS) / t.hopMs; }
    else { scale = LIFT_SCALE - (LIFT_SCALE - 1) * ease(Math.min(1, (local - LIFT_MS - travel) / LAND_MS)); at = t.pts.length - 1; }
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
}

function stopMoveAnimation() {
  if (moving) cancelAnimationFrame(moving.frame);
  moving = null;
  if (gAnim) gAnim.innerHTML = "";
}

// ---------- Choosing a play: card, then peg(s) ----------

const cardMoves = () => (sel.card === null ? [] : state.game.moves[sel.card]);
const cardRank = () => state.game.hand[sel.card].rank;

// A 7 is chosen a piece at a time: any peg, any number of steps, the same peg again,
// until all 7 are used. A moved peg can be clicked to take steps back. The server
// works out what's allowed; the player presses Play 7 at the end.
function requestSeven(segments) {
  sel.loading = true;
  send({ type: "seven", card: sel.card, segments, turn_seq: state.game.turn_seq });
}

function selectableKeys() {
  const set = new Set();
  if (!myTurn() || sel.card === null) return set;
  const g = state.game, ctl = g.control, moves = cardMoves(), rank = cardRank();
  if (rank === "10") {
    if (sel.swapFrom === null) moves.forEach((m) => set.add(key(ctl, m.peg)));
    else moves.filter((m) => m.peg === sel.swapFrom).forEach((m) => set.add(key(m.target[0], m.target[1])));
    return set;
  }
  if (rank === "7") {
    if (sel.splitPeg || !sel.seven || sel.loading) return set;
    sel.seven.choices.forEach((c) => set.add(key(c.color, c.num)));
    return set;
  }
  moves.forEach((m) => { if (m.peg !== null) set.add(key(ctl, m.peg)); });
  if (moves.some((m) => m.kind === "enter")) {
    g.pegs.filter((p) => p.color === ctl && p.zone === "base").forEach((p) => set.add(key(p.color, p.num)));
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
  const rank = cardRank();
  if (rank === "10") return "10: click your peg to swap";
  if (rank === "7") {
    if (!sel.seven) return "7: ...";
    const left = sel.seven.left;
    if (left === 0) return "7 used: press Play 7, or click a moved peg to take steps back";
    const back = sel.seven.segments.length ? ", or a moved peg to take steps back" : "";
    return `7: click a peg to move (${left} step${left === 1 ? "" : "s"} left)${back}`;
  }
  return `${state.game.hand[sel.card].label}: click the peg to move`;
}

function sendPlay(card, move, seven = null) {
  // Ignore further clicks until the server answers (a new state, or an error).
  const msg = { type: "play", card, move, turn_seq: state.game.turn_seq };
  if (seven) msg.seven = seven;
  send(msg);
  sel.pending = true;
  sel.msg = "Sending...";
  render();
}

function finishSeven() {
  if (sel.pending || sel.loading || !sel.seven || sel.seven.left !== 0) return;
  sendPlay(sel.card, null, sel.seven.segments);
}
$("done").onclick = finishSeven;

function clickCard(i) {
  if (!myTurn() || sel.pending) return;
  const g = state.game;
  if (g.skip_pending) return sendPlay(i, null);
  const laid = myLaid();
  if (laid !== null) {
    if (i !== laid) sel.msg = `Card laid is card played - you have to play your ${g.hand[laid].label}. ${promptFor()}`;
  } else if (!g.playable[i]) {
    sel = freshSel(`${g.hand[i].label} can't move right now - pick another card`);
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
      sel.swapFrom = num;
      sel.msg = "Now click the peg to swap places with";
      return render();
    }
    return sendPlay(sel.card, moves.findIndex((m) => m.peg === sel.swapFrom && m.target[0] === color && m.target[1] === num));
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
    ? moves.findIndex((m) => m.kind === "enter")
    : moves.findIndex((m) => m.peg === num && m.kind !== "enter");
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
  if (e.key === "Enter") finishSeven();
  const n = parseInt(e.key, 10);
  if (n >= 1 && n <= 9) {
    if (sel.splitPeg) chooseSteps(n);
    else clickCard(n - 1);
  }
});

// ---------- Start ----------

(async function init() {
  layout = await (await fetch("/api/layout")).json();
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
})();
