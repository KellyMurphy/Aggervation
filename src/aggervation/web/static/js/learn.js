// How to play (/learn): lessons on a practice table. The server sets out each one and says what to do
// (tutorial.py); this shows it above the board. Everything else is the ordinary game page.
"use strict";

const LEARN = "learn"; // stands in for a game's code: the practice table is at /ws/learn

function enterLessons() {
  document.body.classList.add("learning"); // hides what a lesson doesn't need (style.css)
  code = LEARN;
  loadRecordings();
  connect();
}

// Added to the connection's address, so a reload comes back to the same lesson.
const lessonQuery = () => (code === LEARN ? `&lesson=${parseInt(sessionStorage.aggLesson, 10) || 0}` : "");

const lessonDone = () => !!(state && state.lesson && state.lesson.done);

// Is this peg one the lesson is pointing at?
const lessonPeg = (color, num) => !!(state.lesson && state.lesson.pegs.some(([c, n]) => c === color && n === num));

function goToLesson(number) {
  send({ type: "lesson", number });
}

// ---- Reading the lessons aloud ----
// Every line a lesson can say is recorded (tools/record_lessons.py); lines.json says which file is which.
const VOICE = "/static/voice/";
const voicePlayer = new Audio(); // one player for everything: phones only let one that's been tapped to life carry on
let recordings = null; // line -> file, once loaded
let waiting = []; // files still to play after this one
let spokenStep = null; // the step last read out, so a redraw doesn't start it again

const readsAloud = () => localStorage.aggReadAloud !== "0"; // on unless they've turned it off

async function loadRecordings() {
  try {
    recordings = await (await fetch(`${VOICE}lines.json`)).json();
  } catch { return; } // no button, then
  showReadAloud();
  readLesson();
}

function playNext() {
  const file = waiting.shift();
  if (!file) return;
  voicePlayer.src = VOICE + file;
  voicePlayer.play().catch((e) => {
    // Browsers may stay silent until the page has been clicked: then the first click starts it (below).
    // (Any other error just means the next line cut this one short.)
    if (e.name === "NotAllowedError") { stopReading(); spokenStep = null; }
  });
}
voicePlayer.onended = playNext;

function stopReading() {
  waiting = [];
  voicePlayer.pause();
}

function readAloud(...lines) {
  if (!recordings || !readsAloud()) return;
  stopReading();
  waiting = lines.map((line) => recordings[line]).filter(Boolean);
  playNext();
}

function readLesson() {
  const l = state && state.lesson;
  if (!l || !recordings || !readsAloud()) return;
  const step = `${l.number}: ${l.text}`;
  if (step === spokenStep) return;
  const newLesson = !spokenStep || !spokenStep.startsWith(`${l.number}:`);
  spokenStep = step;
  if (newLesson) readAloud(l.titles[l.number], l.text);
  else readAloud(l.text);
}

function showReadAloud() {
  $("lesson-speak").classList.toggle("hidden", !recordings);
  $("read-aloud").checked = readsAloud();
}

$("read-aloud").onchange = () => {
  localStorage.aggReadAloud = $("read-aloud").checked ? "1" : "0";
  spokenStep = null;
  if (readsAloud()) readLesson();
  else stopReading();
};
// The first click anywhere, if the browser wouldn't play before it. (Not on the checkbox: that sees to itself.)
document.addEventListener("click", (e) => {
  if (!spokenStep && !$("lesson-speak").contains(e.target)) readLesson();
});

function renderLesson() {
  const l = state && state.lesson;
  $("lesson").classList.toggle("hidden", !l);
  if (!l) return;
  sessionStorage.aggLesson = l.number;
  const last = l.number === l.titles.length - 1;
  $("lesson-count").textContent = `Lesson ${l.number + 1} of ${l.titles.length}`;
  $("lesson-title").textContent = l.titles[l.number];
  $("lesson-text").textContent = l.text;
  $("lesson").classList.toggle("done", l.done);
  $("lesson-back").disabled = l.number === 0;
  $("lesson-next").textContent = last ? "Play a game" : l.done ? "Next lesson" : "Skip";
  $("lesson-next").classList.toggle("primary", l.done);
  $("lesson-next").classList.toggle("hidden", last && !l.done);
  showReadAloud();
  readLesson();
}

function leaveLessons() {
  delete sessionStorage.aggLesson; // next time, start from the beginning
  if (window.opener) window.close(); // opened from a game: back to that tab
  location.href = "/";
}

$("lesson-back").onclick = () => goToLesson(state.lesson.number - 1);
$("lesson-again").onclick = () => { goToLesson(state.lesson.number); spokenStep = null; };
$("lesson-next").onclick = () => {
  if (state.lesson.number === state.lesson.titles.length - 1) leaveLessons();
  else goToLesson(state.lesson.number + 1);
};
$("lesson-leave").onclick = leaveLessons;
$("how-to-play").onclick = () => { delete sessionStorage.aggLesson; location.href = "/learn"; };
// At the table: in a new tab, so the game stays open in this one. (The new tab gets a copy of sessionStorage.)
$("table-how-to-play").onclick = () => { delete sessionStorage.aggLesson; window.open("/learn", "_blank"); };
