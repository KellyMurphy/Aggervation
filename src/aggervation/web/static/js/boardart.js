// How the board looks: colours, sizes, the wood, the holes and the engraving. Both the game page and the
// admin portal's viewer draw their board with this file (admin.py serves it), so they always match.
// It uses nothing from the other files.
"use strict";

const HEX = { RED: "#ed1c24", GREEN: "#009d48", ORANGE: "#f7941d", BLUE: "#034ea2", YELLOW: "#ffd400", PURPLE: "#b07cc6" };
const SVGNS = "http://www.w3.org/2000/svg";
const HOLE_R = 15, PEG_R = 12, RING_R = 21;

function lighten(hex, amount = 0.4) {
  const n = parseInt(hex.slice(1), 16);
  const ch = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v + (255 - v) * amount));
  return `rgb(${ch.join(",")})`;
}

function svg(tag, attrs, parent) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

// The shine on a plain peg.
function drawShine(parent, x = 0, y = 0) {
  svg("circle", { cx: x - 4, cy: y - 4, r: 3, fill: "#fff", "pointer-events": "none" }, parent);
}

// A shape for each colour, drawn on its pegs if the player asks (pegmarks.js). Colours that look alike to
// a colourblind player get shapes that don't: red and green, blue and purple, green and orange, orange and yellow.
const MARKS = {
  RED: ["circle", { r: 5 }],
  GREEN: ["path", { d: "M-2 -7H2V-2H7V2H2V7H-2V2H-7V-2H-2Z" }], // plus
  ORANGE: ["path", { d: "M0 -7.5L7 5H-7Z" }], // triangle
  BLUE: ["path", { d: "M0 -7A7 7 0 1 0 0 7A7 7 0 1 0 0 -7ZM0 -3.5A3.5 3.5 0 1 1 0 3.5A3.5 3.5 0 1 1 0 -3.5Z", "fill-rule": "evenodd" }], // ring
  YELLOW: ["rect", { x: -7.5, y: -2.5, width: 15, height: 5 }], // bar
  PURPLE: ["rect", { x: -5.5, y: -5.5, width: 11, height: 11 }],
};
const DARK_MARKS = ["ORANGE", "YELLOW", "PURPLE"]; // white wouldn't show up on these

function drawMark(parent, color, transform = "") {
  const [tag, shape] = MARKS[color];
  svg(tag, { ...shape, fill: DARK_MARKS.includes(color) ? "#1a1412" : "#fff", transform, class: "peg-mark", "pointer-events": "none" }, parent);
}

// The board's wood: muted grain from stretched noise, wavered a little, on a warm gradient. Drawn as an
// image (one picture, made once) rather than a live filter, so moving pegs don't make it redraw.
function woodImage(w, h, lakeside) {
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
  if (lakeside) {
    src = src.replaceAll("#d9b07f", "#a17048").replaceAll("#c49a6c", "#855432")
      .replaceAll("#b68c60", "#51311f").replaceAll("#6b4423", "#38251b")
      .replace("0.9 0 0 0 -0.33", "0.55 0 0 0 -0.23");
  }
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(src);
}

// Decoration only: preserve every original hole and keep the engraving upright for each seat.
// Returns the engraving, so the page can turn it upright.
function decorateLakesideBoard(root, layout, boardTitle, centre) {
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
  const startColors = Object.fromEntries(layout.order.map((c) => [layout.players[c].start_index, lighten(HEX[c], 0.25)]));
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
  title.textContent = "Aggravation";
  // The drawing below was laid out for the 4-player board's centre (625, 625); move it to this one's.
  const shift = w / 2 - 625;
  // Higher above a picture or the clock, which sit in the exact centre.
  const isPicture = !["pines", "santa", "clock"].includes(centre); // a holiday's
  title.setAttribute("y", String((centre === "pines" ? 480 : centre === "clock" ? 440 : isPicture ? 398 : 412) + shift));
  Object.assign(title.style, { fontFamily: "Georgia,serif", fontSize: "66px",
    fill: "#301f16", stroke: "#d6a571", strokeOpacity: ".5" });
  const moved = svg("g", { transform: `translate(${shift} ${shift})` }, engraving);
  if (centre === "santa") drawSanta(moved);
  else if (centre === "clock") drawClockCase(moved);
  else if (isPicture) drawPicture(moved, centre);
  else drawPines(moved);
  if (centre !== "clock") svg("text", { x: 625, y: centre === "pines" ? 790 : isPicture ? 842 : 825, "text-anchor": "middle", fill: "#34251b", stroke: "#b98252",
    "stroke-width": ".5", "font-family": "Georgia,serif", "font-size": 19,
    "letter-spacing": 5 }, moved).textContent = "UP NORTH";
  return engraving;
}

// The middle of the Up North board: pines beside a lake.
function drawPines(parent) {
  const art = svg("g", { stroke: "#30231b", "stroke-width": 4, fill: "none", opacity: ".78",
    "stroke-linecap": "round", "stroke-linejoin": "round" }, parent);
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
}

// The middle of the Winter Wonderland board: Santa in a round window. The page lays falling snow over it
// (#santa-snow in style.css), sized with SANTA_WINDOW: its radius.
const SANTA_WINDOW = 155;
function drawSanta(parent) {
  const art = svg("g", { transform: "translate(625 625)", "stroke-linecap": "round", "stroke-linejoin": "round" }, parent);
  art.innerHTML = `
    <defs>
      <clipPath id="santa-window"><circle r="160"/></clipPath>
      <radialGradient id="santa-sky" cy="40%" r="65%">
        <stop stop-color="#47748a"/><stop offset="1" stop-color="#142f40"/>
      </radialGradient>
      <linearGradient id="santa-red" x1="0" y1="0" x2="1" y2="1">
        <stop stop-color="#d13a35"/><stop offset="1" stop-color="#8f1c20"/>
      </linearGradient>
      <linearGradient id="santa-beard" x1="0" y1="0" x2="0" y2="1">
        <stop stop-color="#fffdf6"/><stop offset="1" stop-color="#d9dfe0"/>
      </linearGradient>
    </defs>
    <circle r="160" fill="url(#santa-sky)"/>
    <g clip-path="url(#santa-window)">
      <!-- coat -->
      <path d="M-150 175 Q-142 78 -62 62 H62 Q142 78 150 175 Z" fill="url(#santa-red)" stroke="#5f1216" stroke-width="3"/>
      <!-- hat, folded over to the right -->
      <path d="M-72 -46 Q-66 -132 6 -138 Q80 -136 104 -48 Q84 -76 60 -80 Q68 -62 70 -46 Z"
        fill="url(#santa-red)" stroke="#5f1216" stroke-width="3"/>
      <path d="M60 -80 Q44 -100 22 -104" fill="none" stroke="#5f1216" stroke-width="3"/>
      <!-- face -->
      <ellipse cy="-6" rx="66" ry="58" fill="#efb990"/>
      <circle cx="-40" cy="12" r="15" fill="#e0785f" opacity=".6"/>
      <circle cx="40" cy="12" r="15" fill="#e0785f" opacity=".6"/>
      <!-- beard -->
      <path d="M-68 -26 Q-90 10 -82 50 Q-80 84 -54 98 Q-42 124 -20 124 Q0 142 20 124 Q42 124 54 98
        Q80 84 82 50 Q90 10 68 -26 Q62 10 42 24 Q20 32 0 26 Q-20 32 -42 24 Q-62 10 -68 -26 Z"
        fill="url(#santa-beard)" stroke="#a9b5b8" stroke-width="2.5"/>
      <path d="M-52 58 Q-46 82 -30 92 M52 58 Q46 82 30 92 M-16 76 Q-14 98 0 110 M20 72 Q20 86 12 96"
        fill="none" stroke="#b9c4c6" stroke-width="3"/>
      <!-- mouth, moustache, nose -->
      <path d="M-17 38 Q0 64 17 38 Z" fill="#8d2b2b"/>
      <path d="M0 22 Q-18 10 -36 22 Q-48 32 -60 26 Q-50 50 -26 46 Q-8 44 0 32 Q8 44 26 46 Q50 50 60 26 Q48 32 36 22 Q18 10 0 22 Z"
        fill="#fffdf6" stroke="#a9b5b8" stroke-width="2.5"/>
      <ellipse cy="12" rx="13" ry="11" fill="#dc8064"/><ellipse cx="-4" cy="8" rx="4" ry="3" fill="#f6c4ab"/>
      <!-- eyes and brows -->
      <circle cx="-25" cy="-8" r="6.5" fill="#2b1c16"/><circle cx="25" cy="-8" r="6.5" fill="#2b1c16"/>
      <circle cx="-23" cy="-10" r="2.2" fill="#fff"/><circle cx="27" cy="-10" r="2.2" fill="#fff"/>
      <path d="M-38 -23 Q-26 -32 -14 -24 M38 -23 Q26 -32 14 -24" fill="none" stroke="#fffdf6" stroke-width="8"/>
      <!-- fur band and bobble -->
      <rect x="-84" y="-66" width="168" height="33" rx="16.5" fill="url(#santa-beard)" stroke="#a9b5b8" stroke-width="2.5"/>
      <circle cx="106" cy="-38" r="19" fill="url(#santa-beard)" stroke="#a9b5b8" stroke-width="2.5"/>
    </g>
    <circle r="160" fill="none" stroke="#30231b" stroke-width="9"/>
    <circle r="165" fill="none" stroke="#bd8958" stroke-width="2"/>`;
}

// The middle of a holiday board: its picture (an address) in a round window like Santa's, a little bigger.
function drawPicture(parent, href) {
  const r = 175;
  const art = svg("g", { transform: "translate(625 625)" }, parent);
  const clip = svg("clipPath", { id: "picture-window" }, art);
  svg("circle", { r }, clip);
  svg("image", { href, x: -r, y: -r, width: r * 2, height: r * 2, "clip-path": "url(#picture-window)" }, art);
  svg("circle", { r, fill: "none", stroke: "#30231b", "stroke-width": 9 }, art);
  svg("circle", { r: r + 5, fill: "none", stroke: "#bd8958", "stroke-width": 2 }, art);
}

// The exact middle of the New Year's board: the case of a digital clock. The page lights it up, and takes it
// away on January 1 (newyear.js).
function drawClockCase(parent) {
  const art = svg("g", { id: "clock-case", transform: "translate(625 625)" }, parent);
  art.innerHTML = `
    <defs>
      <linearGradient id="clock-night" x1="0" y1="0" x2="0" y2="1">
        <stop stop-color="#1b2550"/><stop offset="1" stop-color="#080c20"/>
      </linearGradient>
      <linearGradient id="clock-gold" x1="0" y1="0" x2="1" y2="1">
        <stop stop-color="#fff0bd"/><stop offset=".5" stop-color="#d9a441"/><stop offset="1" stop-color="#8d5f1c"/>
      </linearGradient>
    </defs>
    <rect x="-262" y="-112" width="524" height="224" rx="30" fill="#30231b"/>
    <rect x="-254" y="-104" width="508" height="208" rx="24" fill="url(#clock-night)" stroke="url(#clock-gold)" stroke-width="8"/>`;
}

// Draw an empty board into ``root``: ``layout`` from the server, ``lakeside`` for the Up North look, and
// ``centre`` for what's in the middle of it: "pines", "santa" (Winter Wonderland), "clock" (New Year's)
// or the address of a picture (the holidays).
// Returns the writing in the middle, which the page turns back upright if it turns the board.
function drawBoardArt(root, layout, lakeside, centre = "pines") {
  const [w, h] = layout.viewbox;
  svg("image", { href: woodImage(w, h, lakeside), x: 0, y: 0, width: w, height: h }, root);
  // The game's name across the middle of the board (the open space inside the track).
  const boardTitle = svg("text", { x: w / 2, y: h / 2, class: "board-title" }, root);
  boardTitle.textContent = "Aggravation";
  const pts = layout.track.map(([x, y]) => `${x},${y}`).join(" ");
  svg("polygon", { points: pts, class: "track-line" }, root);
  const starts = {};
  for (const c of layout.order) starts[layout.players[c].start_index] = c;
  layout.track.forEach(([x, y], i) => {
    // A start spot is a dark hole with a thick ring in the player's colour, as on Up North.
    if (starts[i]) svg("circle", { cx: x, cy: y, r: HOLE_R + 3, fill: "#100d0b",
      stroke: lighten(HEX[starts[i]], 0.25), "stroke-width": 6 }, root);
    else svg("circle", { cx: x, cy: y, r: HOLE_R, class: "hole" }, root);
  });
  for (const c of layout.order) {
    for (const [x, y] of layout.players[c].base) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 2 }, root);
    for (const [x, y] of layout.players[c].home) svg("circle", { cx: x, cy: y, r: HOLE_R, fill: "#100d0b", stroke: HEX[c], "stroke-width": 3 }, root);
  }
  return lakeside ? decorateLakesideBoard(root, layout, boardTitle, centre) : boardTitle;
}
