// Moves on the board: pegs travelling hole by hole, and the gates around blocking pegs.
"use strict";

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
