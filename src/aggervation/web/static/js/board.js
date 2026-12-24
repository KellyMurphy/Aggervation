// The board: built as SVG from the server's layout, turned so your colour is at the bottom.
"use strict";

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

function buildBoard() {
  const [w, h] = layout.viewbox;
  board.setAttribute("viewBox", `0 0 ${w} ${h}`);
  board.innerHTML = "";
  // Everything goes in one group so the whole board can be turned (your colour at the bottom).
  root = svg("g", {}, board);
  const theme = document.documentElement.dataset.theme;
  boardTitle = drawBoardArt(root, layout, ["lakeside", "winter", "newyear", "snow"].includes(theme),
    { winter: "santa", newyear: "clock" }[theme]);
  // Santa's snow (winter only) stays put when the board turns: he is always upright, below the centre.
  Object.assign($("santa-snow").style, { top: `${(h / 2 + SANTA_WINDOW.down) / h * 100}%`,
    width: `${SANTA_WINDOW.r * 2 / w * 100}%` });
  placeClock(w, h);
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
    if (lessonPeg(p.color, p.num)) svg("circle", { cx: x, cy: y, r: RING_R + 4, class: "ring-lesson" }, gPegs);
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
