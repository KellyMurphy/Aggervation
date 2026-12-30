// "Marks on pegs": a shape on each colour's pegs, for anyone who finds the colours hard to tell apart.
// Each player's own choice, kept in this browser. The shapes are in boardart.js.
"use strict";

let pegMarks = localStorage.aggPegMarks === "1";

const markBoxes = [$("lobby-peg-marks"), $("table-peg-marks")]; // the waiting room's and the table's
for (const box of markBoxes) {
  box.checked = pegMarks;
  box.onchange = () => {
    pegMarks = box.checked;
    localStorage.aggPegMarks = pegMarks ? "1" : "0";
    for (const other of markBoxes) other.checked = pegMarks;
    render(); // a peg already travelling gets its mark when it lands
  };
}

// The top of a peg at (x, y): its mark, turned back upright if the board is turned, or the usual shine.
function drawPegTop(parent, color, x = 0, y = 0) {
  if (pegMarks) drawMark(parent, color, `translate(${x} ${y}) rotate(${-rotation})`);
  else drawShine(parent, x, y);
}

// A small marked peg in front of a player's name, so the marks can be looked up.
function addMarkKey(el, color) {
  if (!pegMarks) return;
  const icon = svg("svg", { viewBox: "-14 -14 28 28", class: "mark-key", "aria-hidden": "true" });
  svg("circle", { r: PEG_R, fill: HEX[color], class: "peg" }, icon);
  drawMark(icon, color);
  el.prepend(icon);
}
