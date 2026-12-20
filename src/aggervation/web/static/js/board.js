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

// The board's wood: muted grain from stretched noise, wavered a little, on a warm gradient. Drawn as an
// image (one picture, made once) rather than a live filter, so moving pegs don't make it redraw.
function woodImage(w, h) {
  const r = Math.min(w, h) / 2;
  let src = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">
    <defs>
      <radialGradient id="tone" cx="45%" cy="40%" r="65%">
        <stop offset="0" stop-color="#d9b07f"/><stop offset="0.7" stop-color="#c49a6c"/>
        <stop offset="1" stop-color="#b68c60"/>
      </radialGradient>
      <filter id="grain" x="0" y="0" width="100%" height="100%" color-interpolation-filters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency="0.0022 0.065" numOctaves="4" seed="11" result="lines"/>
        <feTurbulence type="fractalNoise" baseFrequency="0.006" numOctaves="2" seed="4" result="warp"/>
        <feDisplacementMap in="lines" in2="warp" scale="45" xChannelSelector="R" yChannelSelector="G" result="wavy"/>
        <feColorMatrix in="wavy" type="matrix"
          values="0 0 0 0 0.45  0 0 0 0 0.29  0 0 0 0 0.16  0.9 0 0 0 -0.33" result="dark"/>
        <feComposite in="dark" in2="SourceGraphic" operator="in" result="streaks"/>
        <feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="streaks"/></feMerge>
      </filter>
    </defs>
    <circle cx="${w / 2}" cy="${h / 2}" r="${r - 5}" fill="url(#tone)" filter="url(#grain)"/>
    <circle cx="${w / 2}" cy="${h / 2}" r="${r - 5}" fill="none" stroke="#6b4423" stroke-width="10"/>
  </svg>`;
  if (document.documentElement.dataset.theme === "lakeside") {
    src = src.replaceAll("#d9b07f", "#a17048").replaceAll("#c49a6c", "#855432")
      .replaceAll("#b68c60", "#51311f").replaceAll("#6b4423", "#38251b")
      .replace("0.9 0 0 0 -0.33", "0.55 0 0 0 -0.23");
  }
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(src);
}

function svg(tag, attrs, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

// Decoration only: preserve every original hole and keep the engraving upright for each seat.
function decorateLakesideBoard() {
  const defs = svg("defs", {}, root);
  defs.innerHTML = `
    <radialGradient id="recess" cx="60%" cy="85%">
      <stop stop-color="#4b3020"/><stop offset=".65" stop-color="#281a13"/>
      <stop offset="1" stop-color="#100d0b"/>
    </radialGradient>
    <linearGradient id="rim-light" x1="0" y1="0" x2="1" y2=".4">
      <stop stop-color="#563621"/><stop offset=".6" stop-color="#a57749"/>
      <stop offset="1" stop-color="#f0b265"/>
    </linearGradient>`;
  const [w, h] = layout.viewbox;
  svg("ellipse", { cx: w / 2, cy: h / 2, rx: w / 2 - 13, ry: h / 2 - 13,
    fill: "none", stroke: "url(#rim-light)", "stroke-width": 5 }, root);
  const startColors = Object.fromEntries(COLORS.map((c) => [layout.players[c].start_index, lighten(HEX[c], 0.25)]));
  root.querySelectorAll(":scope > circle").forEach((hole, i) => {
    hole.style.fill = "url(#recess)";
    hole.style.stroke = i < layout.track.length ? "#ba8e60" : hole.getAttribute("stroke");
    hole.style.strokeWidth = i < layout.track.length ? "2.2" : "4";
    if (startColors[i]) {
      hole.style.stroke = startColors[i];
      hole.style.strokeWidth = "6";
    }
  });

  // Counter-rotate the whole engraving with the title so it reads upright from every seat.
  const engraving = svg("g", { "pointer-events": "none" }, root);
  const title = boardTitle;
  engraving.append(title);
  boardTitle = engraving;
  title.textContent = "Aggravation";
  // The drawing below was laid out for the 4-player board's centre (625, 625); move it to this one's.
  const shift = w / 2 - 625;
  title.setAttribute("y", String(480 + shift));
  Object.assign(title.style, { fontFamily: "Georgia,serif", fontSize: "66px",
    fill: "#301f16", stroke: "#d6a571", strokeOpacity: ".5" });
  const moved = svg("g", { transform: `translate(${shift} ${shift})` }, engraving);
  const art = svg("g", { stroke: "#30231b", "stroke-width": 4, fill: "none", opacity: ".78",
    "stroke-linecap": "round", "stroke-linejoin": "round" }, moved);
  // Decoration stays inside the open center; it adds no playable positions.
  svg("path", { d: "M445 665 Q510 650 568 664 T705 665 T803 657 M470 687 Q535 676 590 687 T768 685 M510 710 Q570 699 622 710 T730 709 M560 730 Q625 721 681 730" }, art);
  for (const [x, y, scale] of [[471, 625, 1], [515, 642, .72], [749, 630, .9], [786, 644, .6]]) {
    const tree = svg("g", { transform: `translate(${x} ${y}) scale(${scale})` }, art);
    svg("path", { d: "M0 -110 L-25 -65 H-12 L-36 -30 H-17 L-44 0 H44 L17 -30 H36 L12 -65 H25 Z",
      fill: "#36271d", stroke: "#bd8958", "stroke-width": 1.3 }, tree);
    svg("path", { d: "M0 0 V20" }, tree);
  }
  svg("path", { d: "M553 630 Q623 613 699 632 M573 644 Q624 636 678 646" }, art);
  svg("path", { d: "M604 569 Q621 554 638 569 M638 569 Q655 554 670 569", "stroke-width": 3 }, art);
  svg("text", { x: 625, y: 790, "text-anchor": "middle", fill: "#34251b", stroke: "#b98252",
    "stroke-width": ".5", "font-family": "Georgia,serif", "font-size": 19,
    "letter-spacing": 5 }, moved).textContent = "UP NORTH";
}

function buildBoard() {
  const [w, h] = layout.viewbox;
  board.setAttribute("viewBox", `0 0 ${w} ${h}`);
  board.innerHTML = "";
  // Everything goes in one group so the whole board can be turned (your colour at the bottom).
  root = svg("g", {}, board);
  svg("image", { href: woodImage(w, h), x: 0, y: 0, width: w, height: h }, root);
  // The game's name across the middle of the board (the open space inside the track).
  boardTitle = svg("text", { x: w / 2, y: h / 2, class: "board-title" }, root);
  boardTitle.textContent = "Aggervation";
  const pts = layout.track.map(([x, y]) => `${x},${y}`).join(" ");
  svg("polygon", { points: pts, class: "track-line" }, root);
  const starts = {};
  for (const c of COLORS) starts[layout.players[c].start_index] = c;
  layout.track.forEach(([x, y], i) => {
    // A start spot is a dark hole with a thick ring in the player's colour, as on Up North.
    if (starts[i]) svg("circle", { cx: x, cy: y, r: HOLE_R + 3, fill: "#100d0b",
      stroke: lighten(HEX[starts[i]], 0.25), "stroke-width": 6 }, root);
    else svg("circle", { cx: x, cy: y, r: HOLE_R, class: "hole" }, root);
  });
  for (const c of COLORS) {
    for (const [x, y] of layout.players[c].base) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 2 }, root);
    for (const [x, y] of layout.players[c].home) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 3 }, root);
  }
  if (document.documentElement.dataset.theme === "lakeside") decorateLakesideBoard();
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
