// Confetti for a win, cards dealt round the table, and announcements that fly out of a seat.
"use strict";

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
  msg.innerHTML = '<div class="congrats-big">Congratulations!</div><div class="congrats-team"></div><div class="congrats-small"></div>';
  // The team gets its own line, so the message fits across a phone.
  if (mine) msg.querySelector(".congrats-team").remove();
  else msg.querySelector(".congrats-team").textContent = team;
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

// ---------- Announcements ("Jacked by ...", "... folds", "... is home"): a card zooms out from a seat, then back ----------

const FLY_TIMES = { grow: 550, hold: 1500, back: 550 };
const FLY_QUICK = { grow: 250, hold: 500, back: 250 }; // a computer folding (BOT_FOLD_DELAY in settings.py)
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
  announce({
    from: j.by,
    text: state.you.seat === j.color ? `Jacked by ${by}` : `${whoIs(j.color)} jacked by ${by}`,
    card: "J",
  });
}

function showFolded(color) {
  announce({
    from: color,
    text: state.you.seat === color ? "You have no playable Cards, Folding" : `${whoIs(color)} folds`,
    card: null, // face down: the cards they couldn't play
    quick: state.seats[color]?.kind === "computer",
  });
}

// The last of a player's pegs is home. In a team game they carry on, playing for their teammates.
function showHome(color) {
  announce({
    from: color,
    text: state.you.seat === color ? "You're home!" : `${whoIs(color)} is home!`,
    card: "🏠",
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
  card.className = "fly-card" + (f.card ? "" : " card-back");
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
  const { grow, hold, back } = f.quick ? FLY_QUICK : FLY_TIMES;
  const total = grow + hold + back;
  const quiet = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (card.animate && !quiet) {
    card.animate([
      { transform: away, opacity: 0.3, offset: 0 },
      { transform: "none", opacity: 1, offset: grow / total },
      { transform: "none", opacity: 1, offset: (grow + hold) / total },
      { transform: away, opacity: 0, offset: 1 },
    ], { duration: total, easing: "ease-in-out", fill: "forwards" });
    msg.animate([
      { opacity: 0, offset: 0 }, { opacity: 0, offset: grow / total * 0.6 },
      { opacity: 1, offset: grow / total }, { opacity: 1, offset: (grow + hold) / total },
      { opacity: 0, offset: Math.min(1, (grow + hold + 150) / total) }, { opacity: 0, offset: 1 },
    ], { duration: total, fill: "forwards" });
  }
  clearTimeout(showFlyout.timer);
  showFlyout.timer = setTimeout(nextFlyout, quiet && !f.quick ? 2200 : total);
}
