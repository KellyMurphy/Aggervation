// Moves on the board: pegs travelling hole by hole, and the gates around blocking pegs.
"use strict";

// ---------- Showing a move ----------

let moving = null; // the move being shown (see animateLegs in peganim.js)

// Returns how long it takes, in ms.
function startMoveAnimation(legs) {
  stopMoveAnimation();
  if (!layout || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  moving = animateLegs(legs, gAnim, holeXY, () => { moving = null; render(); }, drawPegTop);
  return moving.total;
}

function stopMoveAnimation() {
  if (moving) moving.stop();
  moving = null;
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
