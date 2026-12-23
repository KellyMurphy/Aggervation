// Shared by every file: colours, small helpers, the page's state, and the board layout.
// Aggravation online: home -> waiting room -> game, all driven by state pushed from the server.
// The page is plain scripts loaded in order by index.html (no build step). They share their
// top-level names, so a file may use anything from the files before it, and any function
// once the page has loaded.
"use strict";

// The seats in turn order: set from the board being played (4 or 6 players, see useLayout).
let COLORS = ["RED", "GREEN", "BLUE", "YELLOW"];
const RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"];

const $ = (id) => document.getElementById(id);
const title = (s) => s.charAt(0) + s.slice(1).toLowerCase();
const key = (color, num) => `${color}:${num}`;

// Player colours as ink on the paper score pads (yellow on cream needs a lot more depth).
function darken(hex, amount = 0.3) {
  const n = parseInt(hex.slice(1), 16);
  const k = 1 - (hex === HEX.YELLOW ? Math.max(amount, 0.42) : amount);
  const ch = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * k));
  return `rgb(${ch.join(",")})`;
}

// A random id kept in this browser, so refreshing the page rejoins the same seat.
const token = localStorage.aggToken || (localStorage.aggToken = Array.from(
  crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join(""));

let layout = null;   // hole positions from the server, for this game's board
const layouts = {};  // both boards' layouts, by number of players

// Switch to the 4- or 6-player board (the host can change it in the waiting room).
function useLayout(seats) {
  const next = layouts[seats] || layouts[4];
  if (next === layout) return;
  stopMoveAnimation();
  layout = next;
  COLORS = layout.order;
  boardBuilt = false;
}
let state = null;    // latest state from the server
let ws = null;
let code = null;
let lastSeq = null;
let lastHandKey = null; // which hand (deal and hand number) the page last showed
let sel = freshSel();
let boardBuilt = false;
let reviewEnds = 0;  // when the pause to look over the last hand's cards ends (ms)
let reviewTimer = null;

function freshSel(msg = "") {
  // seven: the server's answer for a 7 being chosen (board so far + what can happen next).
  // as: what a joker is being played as. swapFrom: [color, peg number].
  return { card: null, as: null, swapFrom: null, seven: null, splitPeg: null, msg, pending: false, loading: false };
}
