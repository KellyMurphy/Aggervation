// The live connection to the server, and what to do with each update it sends.
"use strict";

// ---------- Connection ----------

function enterRoom(c) {
  code = c;
  history.replaceState(null, "", `/g/${c}`);
  connect();
}

function leaveRoom(message) {
  code = null;
  resetChat();
  stopShowing();
  $("elsewhere").classList.add("hidden");
  state = null;
  $("confirm-dialog").close("dismiss"); // a question about this room no longer applies
  if (ws) ws.close();
  history.replaceState(null, "", "/");
  updateAwake(); // out of the game: the screen may sleep again
  showScreen("home");
  if (message) showError(message);
}

function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const name = encodeURIComponent(localStorage.aggName || "");
  const sock = new WebSocket(`${proto}://${location.host}/ws/${code}?token=${token}&name=${name}${lessonQuery()}`);
  ws = sock;
  sock.onopen = () => ping(sock);
  sock.onmessage = (ev) => {
    clearTimeout(pongTimer); // heard from the server, so the connection is alive
    const msg = JSON.parse(ev.data);
    if (msg.type === "state") receiveState(msg);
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

// This page's own version: the server links each script as /static/js/<name>.js?v=<version>
// (freshness.py).
// Taken from that, not from the first update, so a page left open across an update still
// notices once it joins a game. (null only if the page wasn't served that way.)
let pageVersion = new URL(document.currentScript.src).searchParams.get("v");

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

// ---------- Showing each turn in order ----------
// An update holds everything up to the next choice: a play, everyone who folded after it, and whose
// turn it now is. The page shows those one at a time, and keeps later updates waiting meanwhile, so
// nobody's hand or turn changes before the turns ahead of it have been shown.

let mover = null; // {color, timer}: whose play is being shown on the board

// Players whose fold hasn't been shown yet, in turn order: until it is, they keep their cards and
// aren't marked folded. look: true while someone gets a look at a new hand they can't play.
// {colors: Set, players: {color: {cards, face_down}}, myHand: [cards], look, timer}
let heldFolds = null;

let laterStates = []; // updates to show next, oldest first
const LANDED_MS = 50; // a frame or two, so a peg is drawn in its hole before anything else changes
const WAITING_MAX = 3; // further behind than this (the phone was asleep, say): skip to the newest

// Is something still to be shown before the next player's turn?
function showing() {
  return !!(mover || heldFolds || dealing);
}

// Whose turn the page is showing. The server is often further on.
function turnShown() {
  if (mover) return mover.color;
  if (heldFolds) return heldFolds.colors.values().next().value;
  return state.game.current;
}

function receiveState(s) {
  const last = laterStates.at(-1);
  if (last && last.game.turn_seq === s.game?.turn_seq) laterStates[laterStates.length - 1] = s; // the same turn, updated
  else if (state && state.game && s.game && !document.hidden && laterStates.length < WAITING_MAX &&
    // An announcement still up delays the next play too, but never my own.
    (laterStates.length || showing() || (flyQueue.length && state.game.current !== state.you.seat))) laterStates.push(s);
  else {
    if (laterStates.length || showing()) stopShowing();
    onState(s);
  }
}

// Something has finished being shown: on to the next update, if one is waiting.
function showNext() {
  while (laterStates.length && !showing() && !flyQueue.length) onState(laterStates.shift());
}

// Drop whatever is being shown or waiting (leaving the game, or skipping to the newest update).
function stopShowing() {
  clearTimeout(mover?.timer);
  clearTimeout(heldFolds?.timer);
  mover = heldFolds = null;
  laterStates = [];
  flyQueue.splice(1); // the one on screen finishes by itself
  stopDeal();
}

function holdFolds(folds, handSize, g) {
  if (!folds.length) return;
  heldFolds = {
    colors: new Set(folds),
    players: Object.fromEntries(folds.map((c) => [c, { cards: handSize(c), face_down: handSize(c) }])),
    myHand: g.folded_hand,
    look: false,
    timer: null,
  };
}

// Announce the folds one after another. Each player's cards go as their own announcement comes up.
function announceFolds() {
  if (!heldFolds) return;
  heldFolds.look = false;
  for (const color of [...heldFolds.colors]) {
    showFolded(color, () => {
      if (!heldFolds) return;
      heldFolds.colors.delete(color);
      if (!heldFolds.colors.size) heldFolds = null;
      if (state && state.game) render();
    });
  }
}

// The new cards have gone round. A person who can't play theirs gets a few seconds to look at them.
function afterDeal(g) {
  if (!heldFolds) { setTimeout(showNext); return; } // not at once: onState may still be running
  if (!g.fold_look) { announceFolds(); return; }
  heldFolds.look = true;
  heldFolds.timer = setTimeout(announceFolds, g.fold_look * 1000);
  render();
}

function onState(s) {
  const prevSeq = lastSeq;
  const prevPhase = state ? state.phase : null;
  const prevGame = state && state.game;
  // The server was updated since this page loaded: reload to get the new page (you keep your seat).
  if (s.version) {
    if (pageVersion === null) pageVersion = s.version;
    else if (s.version !== pageVersion) { location.reload(); return; }
  }
  state = s;
  stayAwake();
  useLayout(s.seat_count || 4);
  const seq = s.game ? s.game.turn_seq : null;
  if (seq !== lastSeq) {
    sel = freshSel();
    lastSeq = seq;
    clearErrors();
  }
  // Show the play that just happened (not old ones, e.g. after a refresh or reconnect).
  const fresh = prevSeq !== null && seq === prevSeq + 1 && s.game;
  // A different board altogether (the next lesson, say): drop a move still being shown on the old one.
  if (prevSeq !== null && seq !== prevSeq && !fresh) stopMoveAnimation();
  const moveMs = fresh && s.game.paths && s.game.paths.length ? startMoveAnimation(s.game.paths) || 0 : 0;
  // The game was just won (not a refresh onto the end screen): celebrate once the last peg lands.
  if (prevPhase === "playing" && s.phase === "over" && s.game.winners.length) {
    const winners = s.game.winners.slice();
    setTimeout(() => celebrate(winners), moveMs + 150);
  }
  // Someone's last peg got home, but the game goes on (a win has its own celebration): say so once it lands.
  if (fresh && prevGame && !s.game.winners.length) {
    const home = Object.keys(s.game.players).filter((c) =>
      s.game.players[c].all_home && prevGame.players[c] && !prevGame.players[c].all_home);
    if (home.length) setTimeout(() => { if (state && state.game) home.forEach(showHome); }, moveMs);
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
  const folds = (fresh || fromLobby) && s.game.folded
    ? s.game.folded.filter((c) => s.game.players[c].folded) : [];
  if (newHand) {
    const size = HAND_SIZES[COLORS.length][s.game.hand_number - 1];
    holdFolds(folds, () => size, s.game);
    startDeal(s.game, () => afterDeal(s.game));
  } else if (fresh && prevGame) {
    // The player who just played may fold too, with one card fewer than before.
    const player = prevGame.current;
    holdFolds(folds, (c) => prevGame.players[c].cards - (c === player ? 1 : 0), s.game);
    if (moveMs) {
      mover = { color: player, timer: setTimeout(() => {
        mover = null;
        announceFolds();
        render();
        showNext();
      }, moveMs + LANDED_MS) };
    }
  }
  const review = s.game && s.game.review;
  reviewEnds = review ? Date.now() + review.seconds * 1000 : 0;
  clearInterval(reviewTimer);
  if (review) reviewTimer = setInterval(() => { if (state) render(); }, 500);
  if (!mover && !newHand) announceFolds(); // no pegs to wait for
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
