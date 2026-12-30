// The game table: turn messages, the log, and each player's cards on their side of the board.
"use strict";

function myTurn() {
  const g = state.game;
  return state.phase === "playing" && g && !g.review && !showing() && !lessonDone() && state.you.seat === g.current;
}

// The new hand has been dealt, and someone who can't play it is getting a look before they fold.
function lookingAtDeal() {
  return !!(heldFolds && heldFolds.look);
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
  const current = turnShown();
  const review = showing() ? null : g.review; // the hand's last turns are shown before it's looked over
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
  else if (dealing) turn = `${seatName(g.dealer)} ${g.dealer === s.you.seat ? "are" : "is"} dealing`;
  else if (lookingAtDeal()) turn = "Looking at the new cards";
  else if (review) {
    const secs = Math.max(0, Math.ceil((reviewEnds - Date.now()) / 1000));
    turn = `Hand over - next hand in ${secs}s`;
  }
  else if (myTurn()) turn = "Your turn";
  else if (lessonDone() && current === s.you.seat) turn = "Well done!";
  else {
    const seat = s.seats[current];
    turn = (current === s.you.seat ? "Your turn" : `${seatName(current)}'s turn`) + (seat.kind === "computer" ? " (computer)" : "") +
      (seat.kind === "human" && !seat.connected ? " (disconnected)" : "");
  }
  const { control, controls } = g.players[current];
  if (control !== current && s.phase === "playing" && !review && !dealing && !lookingAtDeal()) {
    turn += ` - moving ${pegsOf(controls || [control])}`;
  }
  $("turn").textContent = turn;
  $("turn").style.color = review ? "" : darken(HEX[current], 0.15);

  renderSeats();

  // Prompt
  const mine = myTurn();
  let prompt = "";
  if (dealing) prompt = "";
  else if (lookingAtDeal()) {
    if (heldFolds.colors.has(s.you.seat)) prompt = "None of your cards can be played, so you'll have to fold this hand.";
  }
  else if (review) prompt = "Have a look at the cards everyone played.";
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
  $("teams-line").textContent = teamsText(g, s.team_size);
  const players = $("players");
  players.innerHTML = "";
  for (const color of COLORS) {
    const p = g.players[color], seat = s.seats[color];
    const div = document.createElement("div");
    div.className = "player" + (color === current && s.phase === "playing" ? " current" : "");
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
    addMarkKey(div.querySelector(".pname"), color);
    div.querySelectorAll(".pstat").forEach((el, i) => { el.textContent = lines[i]; });
    players.appendChild(div);
  }

  // Log, newest first
  const log = $("log");
  log.innerHTML = "";
  // A fold's line comes with its announcement. (They're the newest lines, one for each fold.)
  const told = heldFolds ? g.log.slice(0, -heldFolds.colors.size) : g.log.slice();
  for (const line of told.reverse()) {
    const li = document.createElement("li");
    li.textContent = line;
    log.appendChild(li);
  }
}

// The teams in play, in seat order, e.g. "2 teams of 3: Red, Orange & Yellow vs Green, Blue & Purple".
function teamsText(g, size) {
  if (!size || size < 2) return "Everyone for themselves";
  const teams = [], placed = new Set();
  for (const color of COLORS) {
    if (placed.has(color)) continue;
    const team = [color, ...(g.players[color].team || [])].sort((a, b) => COLORS.indexOf(a) - COLORS.indexOf(b));
    team.forEach((c) => placed.add(c));
    teams.push(team.map(title));
  }
  const joined = teams.map((t) => t.length > 2 ? `${t.slice(0, -1).join(", ")} & ${t.at(-1)}` : t.join(" & "));
  const label = COLORS.length === 4 ? "Partners" : `${teams.length} teams of ${size}`;
  return `${label}: ${joined.join(teams.length === 2 ? " vs " : ", ")}`;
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
  b.className = `playing-card ${cls}` + (card && card.rank === "JOKER" ? " joker" : "");
  if (card) b.textContent = card.label;
  else b.classList.add("card-back");
  if (cls.includes("small")) b.disabled = true; // other players' and played cards are just for looking at
  return b;
}

// What a player holds while their fold waits to be shown.
function heldFold(color) {
  return heldFolds && heldFolds.colors.has(color) ? heldFolds.players[color] : null;
}

function renderSeats() {
  const s = state, g = s.game;
  const review = showing() ? null : g.review; // the hand's last turns are shown before it's looked over
  showSeatAreas();
  for (const color of COLORS) {
    const el = $(`seat-${sideOf(color)}`);
    const p = g.players[color], seat = s.seats[color];
    el.innerHTML = "";
    seatStyle(el, color);
    el.classList.toggle("current", !review && s.phase === "playing" && color === turnShown());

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
    addMarkKey(label, color);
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
      else if (color === s.you.seat) for (const c of g.folded_hand.slice(0, got)) {
        // I'm about to fold these: face up like any other deal, so I can see why.
        const b = cardEl(c);
        b.disabled = true;
        hand.appendChild(b);
      }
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
      if (state.lesson && state.lesson.card === i) b.classList.add("lesson-card");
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
