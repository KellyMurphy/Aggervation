// The New Year's Eve theme: fireworks over the lake, and a digital clock on the board counting down to midnight.
"use strict";

const isNewYear = () => document.documentElement.dataset.theme === "newyear";

// ---------- The countdown ----------

// The lit digits are a layer of their own over the board, so ticking doesn't redraw the board.
let clockArt = null; // the layer's drawing
let clockShows = ""; // what it's showing, so only what changes is touched
let clockDigits = [];

function placeClock(w, h) {
  const box = $("new-year-clock");
  box.innerHTML = "";
  // In the board's own units: the inside of the case, 500 by 200, in the exact centre.
  Object.assign(box.style, { top: `${(h / 2 - 100) / h * 100}%`, width: `${500 / w * 100}%` });
  clockArt = svg("svg", { viewBox: "-250 -100 500 200" }, box);
  clockShows = "";
  tickClock();
}

// A digit's seven bars, a to g: across the top, down the right, across the bottom, up the left, the middle.
const DIGIT_W = 42, DIGIT_H = 78, BAR = 9;
const LIT = ["abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg"];
const BARS = (() => {
  const w = DIGIT_W, m = DIGIT_H / 2, t = BAR / 2, gap = 1.5;
  const across = (y) => `M${gap + t} ${y} l${t} ${-t} H${w - gap - 2 * t} l${t} ${t} l${-t} ${t} H${gap + 2 * t} Z`;
  const down = (x, y) => `M${x} ${y + gap} l${t} ${t} V${y + m - 2 * t - gap} l${-t} ${t} l${-t} ${-t} V${y + gap + t} Z`;
  return { a: across(t), b: down(w - t, t), c: down(w - t, m), d: across(DIGIT_H - t), e: down(t, m), f: down(t, t), g: across(m) };
})();

// What to show: groups of digits, each with a word under it, and a line across the top. In January there's
// no clock: just the year to wish everyone a happy one.
function countdown(now) {
  if (now.getMonth() === 0) return { happy: now.getFullYear(), groups: [] };
  const year = now.getFullYear() + 1;
  const left = Math.max(0, Math.ceil((new Date(year, 0, 1) - now) / 1000));
  const two = (n) => String(n).padStart(2, "0");
  return { top: `COUNTDOWN TO ${year}`, groups: [[two(Math.floor(left / 86400)), "DAYS"], [two(Math.floor(left / 3600) % 24), "HOURS"],
    [two(Math.floor(left / 60) % 60), "MINUTES"], [two(left % 60), "SECONDS"]] };
}

// Lay out unlit digits for these groups; drawn again only when their shape changes (at midnight, say).
function layOutClock({ top, groups, happy }) {
  clockArt.innerHTML = "";
  clockDigits = [];
  $("clock-case").style.display = happy ? "none" : "";
  if (happy) return writeHappyNewYear(happy);
  svg("text", { y: -66, class: "clock-top" }, clockArt).textContent = top;
  const space = 9, between = 30;
  const wide = (text) => text.length * (DIGIT_W + space) - space;
  const total = groups.reduce((sum, [text]) => sum + wide(text), 0) + between * (groups.length - 1);
  const row = svg("g", { transform: `translate(0 5) scale(${Math.min(1, 450 / total)})` }, clockArt);
  let x = -total / 2;
  groups.forEach(([text, word], n) => {
    if (n) for (const y of [-14, 14]) svg("circle", { cx: x - between / 2, cy: y, r: 4.5, class: "lit" }, row);
    svg("text", { x: x + wide(text) / 2, y: 68, class: "clock-word" }, row).textContent = word;
    for (let i = 0; i < text.length; i++) {
      const digit = svg("g", { transform: `translate(${x + i * (DIGIT_W + space)} ${-DIGIT_H / 2})` }, row);
      clockDigits.push(Object.fromEntries(Object.entries(BARS).map(([name, d]) => [name, svg("path", { d }, digit)])));
    }
    x += wide(text) + between;
  });
}

// In place of the clock: gold lettering on the wood, with a star either side of the year.
function writeHappyNewYear(year) {
  clockArt.innerHTML = `<defs><linearGradient id="happy-gold" x1="0" y1="0" x2="0" y2="1">
    <stop stop-color="#fff3c4"/><stop offset=".55" stop-color="#f0bd4e"/><stop offset="1" stop-color="#b87a22"/></linearGradient></defs>`;
  // A set length, so it fits whatever font the device has.
  svg("text", { y: -18, class: "happy", "font-size": 68, textLength: 470, lengthAdjust: "spacingAndGlyphs" }, clockArt)
    .textContent = "Happy New Year";
  svg("text", { y: 82, class: "happy", "font-size": 104 }, clockArt).textContent = year;
  for (const x of [-180, 180]) {
    svg("path", { d: "M0 -30 L7 -7 L30 0 L7 7 L0 30 L-7 7 L-30 0 L-7 -7 Z", transform: `translate(${x} 48)`, class: "happy" }, clockArt);
  }
}

let lastTick = new Date();

function tickClock() {
  const now = new Date(), before = lastTick;
  lastTick = now;
  if (!isNewYear() || !clockArt) return;
  const show = countdown(now);
  const shape = (show.top || show.happy) + show.groups.map(([text]) => text.length).join();
  if (clockShows !== shape) layOutClock(show);
  clockShows = shape;
  [...show.groups.map(([text]) => text).join("")].forEach((n, i) => {
    for (const [name, bar] of Object.entries(clockDigits[i])) bar.setAttribute("class", LIT[n].includes(name) ? "lit" : "unlit");
  });
  // Midnight struck just now (not while the computer was asleep).
  if (now.getFullYear() > before.getFullYear() && now - before < 5000) midnight(now.getFullYear());
}
setInterval(tickClock, 1000);

function midnight(year) {
  const box = document.createElement("div");
  box.className = "celebrate";
  box.setAttribute("aria-live", "polite");
  box.innerHTML = '<div class="congrats"><div class="congrats-big">Happy New Year!</div><div class="congrats-small"></div></div>';
  box.querySelector(".congrats-small").textContent = `Welcome to ${year}`;
  box.style.setProperty("--win", "#d9a441");
  box.style.setProperty("--win2", "#26346b");
  document.body.appendChild(box);
  if (!stillPlease()) {
    popConfetti(box, COLORS);
    for (let i = 0; i < 6; i++) setTimeout(firework, i * 350);
  }
  setTimeout(() => box.remove(), CELEBRATE_MS);
}

// ---------- Fireworks ----------

// Mostly the four-player colours, brightened to show against the night.
const FIREWORK_COLOURS = ["#ff3b3b", "#3d8bff", "#ffd91a", "#2fe06d", "#ff3b3b", "#3d8bff", "#ffd91a", "#2fe06d", "#c07bff", "#fff3d0"];
const FIREWORK_EVERY = 1900; // ms
const stillPlease = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

// One rocket: it climbs into the sky of the background picture and bursts. Only moved and faded, which
// browsers do without redrawing the page.
function firework() {
  const sky = $("lake-scene");
  if (!sky.animate) return;
  const x = window.innerWidth * (0.04 + Math.random() * 0.92), y = window.innerHeight * (0.06 + Math.random() * 0.26);
  const colour = FIREWORK_COLOURS[Math.floor(Math.random() * FIREWORK_COLOURS.length)];
  const burst = document.createElement("div");
  burst.className = "firework";
  Object.assign(burst.style, { left: `${x}px`, top: `${y}px`, color: colour });
  sky.appendChild(burst);
  const spark = () => burst.appendChild(document.createElement("i"));
  const climb = 700;
  spark().animate([{ transform: `translateY(${window.innerHeight * 0.3}px)`, opacity: 0.2 }, { transform: "none", opacity: 1 }],
    { duration: climb, easing: "ease-out", fill: "both" }).onfinish = (e) => e.target.effect.target.remove();
  const size = 70 + Math.random() * 70, count = 26;
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * 2 * Math.PI, reach = size * (i % 2 ? 1 : 0.6);
    const dx = Math.cos(angle) * reach, dy = Math.sin(angle) * reach;
    spark().animate([
      { transform: "none", opacity: 0, easing: "step-end" },
      { transform: "scale(1.4)", opacity: 1, offset: 0.01, easing: "cubic-bezier(.1,.7,.3,1)" },
      { transform: `translate(${dx}px, ${dy}px)`, opacity: 1, offset: 0.55, easing: "ease-in" },
      { transform: `translate(${dx * 1.08}px, ${dy * 1.08 + 28}px) scale(.3)`, opacity: 0 },
    ], { duration: 1700, delay: climb, fill: "both" });
  }
  setTimeout(() => burst.remove(), climb + 1800);
}

setInterval(() => { if (isNewYear() && !document.hidden && !stillPlease()) firework(); }, FIREWORK_EVERY);
