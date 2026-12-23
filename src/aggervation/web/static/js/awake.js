// Keeps a phone's screen from going to sleep during a game, so you can wait for your turn without
// tapping. Browsers allow this only over HTTPS (or localhost); without it, nothing changes.
"use strict";

const AWAKE_IDLE_MS = 10 * 60 * 1000; // nothing played or tapped for this long: let the phone sleep
let awakeLock = null, awakeAsking = false, awakeRefused = false, awakeTimer = null;
let awakeUntil = 0;

const awakeWanted = () => !!code && !!state && state.phase === "playing"
  && document.visibilityState === "visible" && Date.now() < awakeUntil;

// Ask for the screen to stay on, or let it go, to match what's wanted now.
async function updateAwake() {
  if (!navigator.wakeLock || awakeAsking) return;
  if (!awakeWanted()) {
    const lock = awakeLock;
    awakeLock = null;
    if (lock) lock.release().catch(() => {});
    return;
  }
  if (awakeLock) return;
  awakeAsking = true;
  try {
    const lock = await navigator.wakeLock.request("screen");
    awakeLock = lock;
    // The browser lets go by itself when you switch away; it's asked for again on coming back.
    lock.addEventListener("release", () => { if (awakeLock === lock) awakeLock = null; });
    awakeRefused = false;
  } catch { awakeRefused = true; } // e.g. low battery, or it wants a tap first: the next tap or play asks again
  awakeAsking = false;
  if (!awakeRefused && !awakeWanted()) updateAwake(); // the game ended while asking
}

// Something happened in the game (a play, a tap): keep the screen on a while longer.
function stayAwake() {
  awakeUntil = Date.now() + AWAKE_IDLE_MS;
  clearTimeout(awakeTimer);
  awakeTimer = setTimeout(updateAwake, AWAKE_IDLE_MS + 100);
  updateAwake();
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") stayAwake();
});
document.addEventListener("click", stayAwake); // a click also counts as the tap some browsers want
