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

// Players who folded after the last play, held back until that play's pegs have moved:
// they keep their cards (as they were before the play) and aren't marked folded until then.
// Also players who can't play the hand just dealt, held back so a person gets a look at it (look: true).
// {colors: Set, players: {color: previous player info}, myHand: [cards], look, timer}
let heldFolds = null;

function releaseFolds() {
  if (!heldFolds) return;
  const h = heldFolds;
  heldFolds = null;
  clearTimeout(h.timer);
  h.colors.forEach(showFolded);
}

// The new cards have gone round: leave them in hand for a few seconds, then announce the folds.
function lookThenFold(g, folds) {
  const cards = HAND_SIZES[COLORS.length][g.hand_number - 1];
  const colors = folds.filter((c) => g.players[c].folded);
  heldFolds = {
    colors: new Set(colors),
    players: Object.fromEntries(colors.map((c) => [c, { cards, face_down: cards }])),
    myHand: g.folded_hand,
    look: true,
    timer: setTimeout(() => {
      if (!state || !state.game) { heldFolds = null; return; } // left the game meanwhile
      releaseFolds();
      render();
    }, g.fold_look * 1000),
  };
  render();
}

function onState(s) {
  // A new update before the last move finished showing: announce its folds now. But one with no new
  // play (someone's connection dropped, say) doesn't cut short a look at the new cards.
  if (!(heldFolds && heldFolds.look && s.game && s.game.turn_seq === lastSeq)) releaseFolds();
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
  const folds = (fresh || fromLobby) && s.game.folded ? s.game.folded.slice() : [];
  if (newHand) startDeal(s.game, () => {
    if (folds.length && s.game.fold_look) lookThenFold(s.game, folds);
    else folds.forEach(showFolded);
  });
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
