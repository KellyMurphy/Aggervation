// Choosing a play: a card, then peg(s), sent to the server as indexes into its lists.
"use strict";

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
