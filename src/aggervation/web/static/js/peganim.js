// Pegs travelling hole by hole: the peg lifts, passes over each hole on its way, and settles. Both the
// game page and the admin portal's viewer show moves with this file (admin.py serves it).
// It uses only boardart.js.
"use strict";

const LIFT_MS = 170, LAND_MS = 170;            // growing / shrinking
const HOP_MS_MAX = 110, HOP_MS_MIN = 55;       // per hole passed
const TRAVEL_MS_MAX = 1100;                    // long moves go quicker per hole
const BUMP_TRAVEL_MS = 380;                    // a peg sent home flies straight there
const SWAP_SLOW = 4 / 3;                       // a 10's swap plays at 3/4 speed, so it's easy to follow
const LIFT_SCALE = 1.5;

// ``legs``: each peg's route, in order. Legs with the same step move together and steps play
// one after another: the parts of a 7 in the order they were chosen, then any peg knocked home.
// Draws into ``layer`` (an SVG group); ``holeXY(color, zone, index)`` says where a hole is. ``keys``
// in the answer are the pegs it draws ("RED:0"), for the page to leave out until ``onEnd``.
// ``drawTop(group, color)`` draws what's on top of a peg: the shine, unless the page passes its own.
function animateLegs(legs, layer, holeXY, onEnd, drawTop = (g) => drawShine(g)) {
  const steps = [...new Set(legs.map((l) => l.step ?? 0))].sort((a, b) => a - b);
  const pegKey = (l) => `${l.color}:${l.num}`;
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
      const g = svg("g", {}, layer);
      svg("circle", { cx: 0, cy: 3, r: PEG_R, fill: "#0005" }, g); // shadow, to look lifted
      svg("circle", { cx: 0, cy: 0, r: PEG_R, fill: HEX[t.l.color], class: "peg" }, g);
      drawTop(g, t.l.color);
      pegs.set(k, { g, legs: [] });
    }
    pegs.get(k).legs.push(t);
  }
  const total = clock;
  let frame = 0;
  const stop = () => { cancelAnimationFrame(frame); layer.innerHTML = ""; };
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
    if (elapsed < total) frame = requestAnimationFrame(step);
    else { stop(); onEnd(); }
  };
  step(t0); // drawn at once, so the pegs never blink out
  return { keys: new Set(pegs.keys()), total, stop };
}
